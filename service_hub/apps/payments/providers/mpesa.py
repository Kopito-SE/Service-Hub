import base64
from datetime import datetime

from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlparse

import re
from zoneinfo import ZoneInfo

import requests
from django.conf import settings

from django.core.cache import cache
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import logging

logger = logging.getLogger(__name__)

class MpesaError(Exception):
    """Base exception for Daraja integration errors."""


class MpesaRejectedError(MpesaError):
    """Daraja definitively rejected an STK Push request."""


class MpesaOutcomeUnknownError(MpesaError):
    """The STK Push may have reached Daraja, but its outcome is unknown."""


class MpesaClient:
    TOKEN_PATH = "/oauth/v1/generate"
    STK_PUSH_PATH = "/mpesa/stkpush/v1/processrequest"
    STK_QUERY_PATH = "/mpesa/stkpushquery/v1/query"
    C2B_REGISTER_URL_PATH = "/mpesa/c2b/v2/registerurl"
    TOKEN_CACHE_PREFIX = "payments:daraja:access_token"
    CALLBACK_PATH_SUFFIX = "/payments/payment/callback"

    # Daraja returns some pre-dispatch configuration rejections as HTTP 500.
    # errorCode 500.001.1001 is also used for unrelated conditions, so both the
    # code and the message must match before treating one as definite.
    DEFINITE_500_ERROR_CODE = "500.001.1001"
    DEFINITE_500_MESSAGES = ("wrong credentials", "merchant does not exist")

    @classmethod
    def c2b_shortcode(cls):
        """PayBill (C2B) shortcode; defaults to the STK shortcode."""
        return str(
            getattr(settings, "MPESA_C2B_SHORTCODE", "")
            or getattr(settings, "MPESA_SHORTCODE", "")
            or ""
        )

    @classmethod
    def _validate_configuration(cls):
        cls._validate_auth_configuration()

        required = {
            "MPESA_CONSUMER_KEY": settings.MPESA_CONSUMER_KEY,
            "MPESA_CONSUMER_SECRET": settings.MPESA_CONSUMER_SECRET,
            "MPESA_SHORTCODE": settings.MPESA_SHORTCODE,
            "MPESA_PASSKEY": settings.MPESA_PASSKEY,
            "MPESA_CALLBACK_URL": settings.MPESA_CALLBACK_URL,
        }

        missing = [name for name, value in required.items() if not value]
        if missing:
            raise MpesaError(
                "Missing Daraja Configuration: " + ", ".join(missing)
            )

        callback_url = str(settings.MPESA_CALLBACK_URL).strip()
        parsed_callback = urlparse(callback_url)
        if parsed_callback.scheme != "https" or not parsed_callback.netloc:
            raise MpesaError("The Daraja callback must be an absolute HTTPS URL.")

        callback_path = parsed_callback.path.rstrip("/")
        if not callback_path.endswith(cls.CALLBACK_PATH_SUFFIX):
            raise MpesaError(
                "MPESA_CALLBACK_URL must point to the payment callback route "
                "ending in /payments/payment/callback/."
            )

        if settings.MPESA_ENVIRONMENT not in {"sandbox", "production"}:
            raise MpesaError("Invalid Daraja Environment")

    @classmethod
    def _validate_auth_configuration(cls):
        required = {
            "MPESA_CONSUMER_KEY": settings.MPESA_CONSUMER_KEY,
            "MPESA_CONSUMER_SECRET": settings.MPESA_CONSUMER_SECRET,
            "MPESA_BASE_URL": settings.MPESA_BASE_URL,
        }

        missing = [
            name for name, value in required.items()
            if not value
        ]

        if missing:
            raise MpesaError(
                "Missing Daraja configuration: " + ", ".join(missing)
            )

        if settings.MPESA_ENVIRONMENT not in {
            "sandbox",
            "production"
        }:
            raise MpesaError("Invalid Daraja environment.")

    @classmethod
    def register_c2b_urls(cls):
        """
        Register PayBill validation and confirmation URLs with Safaricom Daraja.
        This is an administrative operation, not a customer payment operation.
        """
        cls._validate_auth_configuration()

        shortcode = cls.c2b_shortcode()
        if not shortcode:
            raise MpesaError("MPESA_SHORTCODE is not configured.")

        validation_url = cls._build_c2b_callback_url("validation")
        confirmation_url = cls._build_c2b_callback_url("confirmation")

        response_type = getattr(
            settings,
            "MPESA_C2B_RESPONSE_TYPE",
            "Cancelled",
        )

        if response_type not in {"Completed", "Cancelled"}:
            raise MpesaError(
                "MPESA_C2B_RESPONSE_TYPE must be 'Completed' or 'Cancelled'."
            )

        payload = {
            "ShortCode": shortcode,
            "ResponseType": response_type,
            "ConfirmationURL": confirmation_url,
            "ValidationURL": validation_url,
        }

        token = cls.get_access_token()

        url = (
            f"{settings.MPESA_BASE_URL}"
            f"{cls.C2B_REGISTER_URL_PATH}"
        )

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=(5, 30),
            )
        except requests.RequestException as exc:
            raise MpesaOutcomeUnknownError(
                "The C2B URL registration outcome is unknown."
            ) from exc

        # Refresh an expired access token once.
        if response.status_code in {401, 403}:
            cls._invalidate_access_token()
            token = cls.get_access_token(force_refresh=True)
            headers["Authorization"] = f"Bearer {token}"

            try:
                response = requests.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=(5, 30),
                )
            except requests.RequestException as exc:
                raise MpesaOutcomeUnknownError(
                    "The C2B URL registration outcome is unknown."
                ) from exc

        result = cls._json_payload(response)

        if not response.ok:
            if 400 <= response.status_code < 500:
                description = (
                        result.get("errorMessage")
                        or result.get("ResponseDescription")
                        or result.get("errorCode")
                        or "Daraja rejected C2B URL registration."
                )

                raise MpesaRejectedError(str(description)[:255])

            raise MpesaOutcomeUnknownError(
                f"Daraja returned HTTP {response.status_code} "
                "during C2B URL registration."
            )

        response_code = str(result.get("ResponseCode", ""))

        if response_code and response_code not in {"0", "00000000"}:
            raise MpesaRejectedError(
                str(
                    result.get(
                        "ResponseDescription",
                        "C2B URL registration failed.",
                    )
                )[:255]
            )

        return result

    @classmethod
    def _build_c2b_callback_url(cls, endpoint):
        """
        Build a C2B callback URL using the existing STK callback URL
        as the public domain and API-prefix reference.
        """
        callback_url = getattr(settings, "MPESA_CALLBACK_URL", "")
        callback_token = getattr(settings, "MPESA_CALLBACK_TOKEN", "")

        if not callback_url:
            raise MpesaError("MPESA_CALLBACK_URL is not configured.")

        if not callback_token:
            raise MpesaError("MPESA_CALLBACK_TOKEN is not configured.")

        parsed = urlsplit(callback_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise MpesaError("MPESA_CALLBACK_URL must use HTTPS.")

        expected_suffix = "/payments/payment/callback/"

        if not parsed.path.endswith(expected_suffix):
            raise MpesaError(
                "MPESA_CALLBACK_URL must end with "
                "/payments/payment/callback/"
            )
        api_prefix = parsed.path[:-len(expected_suffix)].rstrip("/")

        new_path = (
            f"{api_prefix}/payments/paybill/{endpoint}/"
        )

        query_params = dict(
            parse_qsl(parsed.query, keep_blank_values=True)
        )

        query_params["token"] = callback_token
        return urlunsplit((
            parsed.scheme,
            parsed.netloc,
            new_path,
            urlencode(query_params),
            "",
        ))

    @staticmethod
    def normalize_phone_number(phone_number):
        digits = re.sub(r"\D", "", str(phone_number))

        if digits.startswith("0") and len(digits) == 10:
            digits = "254" + digits[1:]

        elif digits.startswith("7") and len(digits) == 9:
            digits = "254" + digits

        elif digits.startswith("1") and len(digits) == 9:
            digits = "254" + digits

        if not re.fullmatch(r"254(?:7|1)\d{8}", digits):
            raise MpesaError(
                "Enter a valid Kenyan M-Pesa Number, e.g 2547xxxxxxxx."
            )
        return digits

    @classmethod
    def _token_cache_key(cls):
        environment = getattr(settings, "MPESA_ENVIRONMENT", "unknown")
        consumer_key = getattr(settings, "MPESA_CONSUMER_KEY", "")
        return f"{cls.TOKEN_CACHE_PREFIX}:{environment}:{consumer_key}"

    @classmethod
    def _invalidate_access_token(cls):
        try:
            cache.delete(cls._token_cache_key())
        except Exception:
            # Cache failures must never prevent a payment attempt.
            pass

    @classmethod
    def get_access_token(cls, *, force_refresh=False):
        cls._validate_auth_configuration()

        cache_key = cls._token_cache_key()

        if not force_refresh:
            try:
                cached_token = cache.get(cache_key)
            except Exception:
                cached_token = None

            if cached_token:
                return cached_token

        url = f"{settings.MPESA_BASE_URL}{cls.TOKEN_PATH}"

        try:
            response = requests.get(
                url,
                params={"grant_type": "client_credentials"},
                auth=(
                    settings.MPESA_CONSUMER_KEY,
                    settings.MPESA_CONSUMER_SECRET,
                ),
                timeout=(5, 20),
            )
            response.raise_for_status()
            payload = response.json()

        except (requests.RequestException, ValueError) as exc:
            raise MpesaError(
                "Could not obtain a Daraja access token."
            ) from exc

        token = payload.get("access_token")
        if not token:
            raise MpesaError("Daraja did not return an access token")

        try:
            expires_in = int(payload.get("expires_in", 3599))
        except (TypeError, ValueError):
            expires_in = 3599

        cache_timeout = max(expires_in - 60, 60)
        try:
            cache.set(cache_key, token, timeout=cache_timeout)
        except Exception:
            pass

        return token

    @staticmethod
    def _timestamp():
        # Daraja validates the STK Timestamp against East African Time (UTC+3).
        return datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S")

    @classmethod
    def _build_password(cls, timestamp):
        shortcode = settings.MPESA_SHORTCODE
        password_raw = f"{shortcode}{settings.MPESA_PASSKEY}{timestamp}"
        return base64.b64encode(
            password_raw.encode("utf-8")
        ).decode("utf-8")

    @staticmethod
    def _json_payload(response):
        try:
            payload = response.json()
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _error_details(result):
        """Return Daraja's error code and message, with long numbers masked."""
        def clean(value):
            return re.sub(r"\d{9,}", "[redacted]", str(value or ""))[:150]

        return (
            clean(result.get("errorCode")),
            clean(result.get("errorMessage")),
        )

    @classmethod
    def initiate_stk_push(
        cls,
        *,
        phone_number,
        amount,
        account_reference,
        transaction_desc="Service Hub booking payment",
    ):
        cls._validate_configuration()

        phone = cls.normalize_phone_number(phone_number)
        amount_decimal = Decimal(str(amount))

        if not amount_decimal.is_finite() or amount_decimal <= 0:
            raise MpesaError("The payment amount must be positive.")

        rounded = amount_decimal.quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )

        if amount_decimal != rounded:
            raise MpesaError(
                "M-Pesa STK requires a whole number KES amount."
            )
        amount_int = int(rounded)
        if amount_int < 1:
            raise MpesaError("The STK Push amount must be at least KES 1.")

        # Obtain/refresh the token before generating the timestamp/password so the
        # timestamp is as close as possible to the actual STK request.
        token = cls.get_access_token()
        timestamp = cls._timestamp()
        shortcode = settings.MPESA_SHORTCODE
        password = cls._build_password(timestamp)

        payload = {
            "BusinessShortCode": shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": amount_int,
            "PartyA": phone,
            "PartyB": shortcode,
            "PhoneNumber": phone,
            "CallBackURL": settings.MPESA_CALLBACK_URL,
            "AccountReference": str(account_reference)[:12],
            "TransactionDesc": str(transaction_desc)[:13],
        }

        url = f"{settings.MPESA_BASE_URL}{cls.STK_PUSH_PATH}"

        # Use the already-fetched token for the first call; the helper will refresh
        # it if Daraja rejects the cached token.
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        try:
            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=(5, 30),
            )
        except requests.ConnectTimeout as exc:
            # No connection was made, so Daraja never got the request.
            raise MpesaError(
                "Could not connect to Daraja. The STK Push was not sent."
            ) from exc
        except requests.RequestException as exc:
            logger.warning(
                "Daraja STK transport error: %s", type(exc).__name__
            )
            raise MpesaOutcomeUnknownError(
                "The STK Push outcome is unknown. Check its status before trying again."
            ) from exc

        if response.status_code in {401, 403}:
            cls._invalidate_access_token()
            token = cls.get_access_token(force_refresh=True)
            headers["Authorization"] = f"Bearer {token}"
            try:
                response = requests.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=(5, 30),
                )
            except requests.ConnectTimeout as exc:
                # No connection was made, so Daraja never got the request.
                raise MpesaError(
                    "Could not connect to Daraja. The STK Push was not sent."
                ) from exc
            except requests.RequestException as exc:
                logger.warning(
                    "Daraja STK transport error: %s", type(exc).__name__
                )
                raise MpesaOutcomeUnknownError(
                    "The STK Push outcome is unknown. Check its status before trying again."
                ) from exc

        result = cls._json_payload(response)
        error_code, error_message = cls._error_details(result)
        logger.log(
            logging.INFO if response.ok else logging.WARNING,
            "Daraja STK response: status=%s error_code=%s error_message=%s",
            response.status_code,
            error_code,
            error_message,
        )

        if not response.ok:
            if 400 <= response.status_code < 500:
                description = (
                    result.get("errorMessage")
                    or result.get("ResponseDescription")
                    or result.get("errorCode")
                    or f"Daraja rejected the STK Push request (HTTP {response.status_code})."
                )
                raise MpesaRejectedError(str(description)[:255])

            if error_code == cls.DEFINITE_500_ERROR_CODE and any(
                text in error_message.lower()
                for text in cls.DEFINITE_500_MESSAGES
            ):
                raise MpesaRejectedError(error_message)

            details = " ".join(filter(None, (error_code, error_message)))
            raise MpesaOutcomeUnknownError(
                (
                    f"Daraja returned HTTP {response.status_code}; "
                    f"the STK Push outcome is unknown. {details}"
                ).strip()[:255]
            )

        response_code = str(result.get("ResponseCode", ""))
        if response_code and response_code != "0":
            raise MpesaRejectedError(
                str(
                    result.get(
                        "ResponseDescription",
                        "Daraja rejected the STK Push request.",
                    )
                )[:255]
            )

        if not result.get("CheckoutRequestID"):
            raise MpesaOutcomeUnknownError(
                f"Daraja returned HTTP {response.status_code} without a "
                "CheckoutRequestID; the STK Push outcome is unknown."
            )

        return result

    @classmethod
    def query_stk_push(cls, *, checkout_request_id):
        cls._validate_configuration()

        if not checkout_request_id:
            raise MpesaError("A CheckoutRequestID is required for an STK Query.")

        token = cls.get_access_token()
        timestamp = cls._timestamp()
        payload = {
            "BusinessShortCode": settings.MPESA_SHORTCODE,
            "Password": cls._build_password(timestamp),
            "Timestamp": timestamp,
            "CheckoutRequestID": str(checkout_request_id),
        }

        url = f"{settings.MPESA_BASE_URL}{cls.STK_QUERY_PATH}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=(5, 20),
            )
        except requests.RequestException as exc:
            raise MpesaOutcomeUnknownError(
                "The STK Query outcome is unknown. Keep the payment pending and try again later."
            ) from exc

        if response.status_code in {401, 403}:
            cls._invalidate_access_token()
            token = cls.get_access_token(force_refresh=True)
            headers["Authorization"] = f"Bearer {token}"
            try:
                response = requests.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=(5, 20),
                )
            except requests.RequestException as exc:
                raise MpesaOutcomeUnknownError(
                    "The STK Query outcome is unknown. Keep the payment pending and try again later."
                ) from exc

        result = cls._json_payload(response)

        if not response.ok:
            if 400 <= response.status_code < 500:
                description = (
                    result.get("errorMessage")
                    or result.get("ResponseDescription")
                    or result.get("errorCode")
                    or f"Daraja rejected the STK Query (HTTP {response.status_code})."
                )
                raise MpesaRejectedError(str(description)[:255])

            raise MpesaOutcomeUnknownError(
                f"Daraja returned HTTP {response.status_code}; the STK Query outcome is unknown."
            )

        return result

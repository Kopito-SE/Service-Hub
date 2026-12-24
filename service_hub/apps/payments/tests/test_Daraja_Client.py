
from unittest.mock import patch, Mock

from django.test import TestCase, override_settings
from django.core.cache import cache

from apps.payments.providers.mpesa import MpesaClient, MpesaError


@override_settings(
    MPESA_ENVIRONMENT="sandbox",
    MPESA_BASE_URL="https://sandbox.safaricom.co.ke",
    MPESA_CONSUMER_KEY="test-consumer-key",
    MPESA_CONSUMER_SECRET="test-consumer-secret",
    MPESA_SHORTCODE="174379",
    MPESA_C2B_SHORTCODE="600584",
    MPESA_PASSKEY="test-passkey",
    MPESA_CALLBACK_URL=(
        "https://example.ngrok-free.app/"
        "api/payments/payment/callback/"
    ),
    MPESA_CALLBACK_TOKEN="test-token",
    MPESA_C2B_RESPONSE_TYPE="Cancelled",
)
class MpesaClientTest(TestCase):

    def setUp(self):
        cache.clear()

    def test_normalizes_kenyan_phone_numbers(self):
        self.assertEqual(
            MpesaClient.normalize_phone_number("0712345678"),
            "254712345678",
        )

        self.assertEqual(
            MpesaClient.normalize_phone_number("712345678"),
            "254712345678",
        )

        self.assertEqual(
            MpesaClient.normalize_phone_number("+254712345678"),
            "254712345678",
        )

    def test_rejects_invalid_phone_number(self):
        with self.assertRaises(MpesaError):
            MpesaClient.normalize_phone_number("12345")

    @patch("apps.payments.providers.mpesa.requests.post")
    @patch("apps.payments.providers.mpesa.requests.get")
    def test_initiates_stk_push(self, mock_get, mock_post):
        token_response = Mock()
        token_response.json.return_value = {
            "access_token": "fake-access-token",
            "expires_in": "3599",
        }
        token_response.raise_for_status.return_value = None
        mock_get.return_value = token_response

        stk_response = Mock()
        stk_response.ok = True
        stk_response.status_code = 200
        stk_response.json.return_value = {
            "ResponseCode": "0",
            "ResponseDescription": "Success. Request accepted for processing",
            "MerchantRequestID": "merchant-123",
            "CheckoutRequestID": "checkout-123",
        }
        mock_post.return_value = stk_response

        result = MpesaClient.initiate_stk_push(
            phone_number="0712345678",
            amount=100,
            account_reference="SH123",
        )

        self.assertEqual(
            result["CheckoutRequestID"],
            "checkout-123",
        )

        mock_get.assert_called_once()
        mock_post.assert_called_once()

        request_kwargs = mock_post.call_args.kwargs
        payload = request_kwargs["json"]

        self.assertEqual(payload["Amount"], 100)
        self.assertEqual(payload["PhoneNumber"], "254712345678")
        self.assertEqual(payload["PartyA"], "254712345678")

        self.assertEqual(
            payload["CallBackURL"],
            "https://example.ngrok-free.app/"
            "api/payments/payment/callback/",
        )

        self.assertEqual(
            request_kwargs["headers"]["Authorization"],
            "Bearer fake-access-token",
        )

    @patch("apps.payments.providers.mpesa.requests.post")
    @patch("apps.payments.providers.mpesa.requests.get")
    def test_stk_query_returns_provider_result(self, mock_get, mock_post):
        token_response = Mock()
        token_response.json.return_value = {
            "access_token": "fake-access-token",
            "expires_in": "3599",
        }
        token_response.raise_for_status.return_value = None
        mock_get.return_value = token_response

        query_response = Mock()
        query_response.status_code = 200
        query_response.ok = True
        query_response.json.return_value = {
            "ResponseCode": "0",
            "ResponseDescription": (
                "The service request has been accepted successfully"
            ),
            "MerchantRequestID": "merchant-123",
            "CheckoutRequestID": "checkout-123",
            "ResultCode": "1032",
            "ResultDesc": "Request cancelled by user.",
        }
        mock_post.return_value = query_response

        result = MpesaClient.query_stk_push(
            checkout_request_id="checkout-123"
        )

        self.assertEqual(result["ResultCode"], "1032")
        self.assertEqual(result["CheckoutRequestID"], "checkout-123")
        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(mock_post.call_count, 1)

        self.assertIn(
            "/mpesa/stkpushquery/v1/query",
            mock_post.call_args.args[0],
        )

    @patch("apps.payments.providers.mpesa.requests.get")
    def test_access_token_is_cached(self, mock_get):
        token_response = Mock()
        token_response.json.return_value = {
            "access_token": "cached-token",
            "expires_in": "3599",
        }
        token_response.raise_for_status.return_value = None
        mock_get.return_value = token_response

        self.assertEqual(
            MpesaClient.get_access_token(),
            "cached-token",
        )

        self.assertEqual(
            MpesaClient.get_access_token(),
            "cached-token",
        )

        mock_get.assert_called_once()

    @patch("apps.payments.providers.mpesa.requests.post")
    @patch("apps.payments.providers.mpesa.requests.get")
    def test_registers_c2b_urls(self, mock_get, mock_post):
        token_response = Mock()
        token_response.json.return_value = {
            "access_token": "fake-access-token",
            "expires_in": "3599",
        }
        token_response.raise_for_status.return_value = None
        mock_get.return_value = token_response

        registration_response = Mock()
        registration_response.status_code = 200
        registration_response.ok = True
        registration_response.json.return_value = {
            "ResponseCode": "0",
            "ResponseDescription": "Success",
            "OriginatorCoversationID": "registration-123",
        }
        mock_post.return_value = registration_response

        result = MpesaClient.register_c2b_urls()

        self.assertEqual(result["ResponseCode"], "0")

        mock_get.assert_called_once()
        mock_post.assert_called_once()

        request_kwargs = mock_post.call_args.kwargs

        self.assertIn(
            "/mpesa/c2b/v2/registerurl",
            mock_post.call_args.args[0],
        )

        payload = request_kwargs["json"]

        self.assertEqual(payload["ShortCode"], "600584")
        self.assertEqual(payload["ResponseType"], "Cancelled")

        self.assertEqual(
            payload["ValidationURL"],
            "https://example.ngrok-free.app/"
            "api/payments/paybill/validation/?token=test-token",
        )

        self.assertEqual(
            payload["ConfirmationURL"],
            "https://example.ngrok-free.app/"
            "api/payments/paybill/confirmation/?token=test-token",
        )

        self.assertEqual(
            request_kwargs["headers"]["Authorization"],
            "Bearer fake-access-token",
        )

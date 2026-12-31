import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.bookings.interfaces import (
    BookingInterfaceError,
    get_booking_for_update
)
from apps.events.interfaces import(
    EventsInterface,
    PaymentFailed,
    PaymentSucceeded
)

from ..models import Payment
from apps.payments.providers.mpesa import (
    MpesaClient,
    MpesaError,
    MpesaRejectedError,
    MpesaOutcomeUnknownError,
)
from .balances import get_outstanding_amount
from .payment_service import PaymentService

from apps.payments.providers.base import PaymentInitiationRequest
from apps.payments.providers.registry import payment_provider_registry

from apps.payments.utils.phone import normalize_phone_number
from rest_framework.exceptions import ValidationError

logger = logging.getLogger(__name__)


class MpesaPaymentService:

    @staticmethod
    def _pending_retry_window():
        """
        Return the age after which a pending STK attempt may be superseded
        by a fresh manual initiation.

        This is intentionally configurable through Django settings and defaults
        to 10 minutes. A fresh pending attempt is still protected from duplicate
        STK requests during this window.
        """
        try:
            minutes = int(getattr(settings, "MPESA_PENDING_RETRY_MINUTES", 10))
        except (TypeError, ValueError):
            minutes = 10

        return timedelta(minutes=max(1, minutes))

    @staticmethod
    def _normalize_phone(phone_number):
        try:
            return normalize_phone_number(phone_number)
        except ValueError as exc:
            raise MpesaError(str(exc)) from exc

    @staticmethod
    def _get_or_create_pending_payment(
        *, booking_id, amount, phone_number, recorded_by, allow_guest=False
    ):
        """
        Atomically prevent two active M-Pesa attempts for the same booking.

        The booking row is locked only while checking/creating the local payment
        record. The network call to Daraja happens after this transaction commits,
        so a slow Safaricom response never holds the booking lock.
        """
        normalized_phone = MpesaPaymentService._normalize_phone(phone_number)

        with transaction.atomic():
            booking = PaymentService._get_locked_booking(booking_id)

            # Prevent a second M-Pesa payment channel from being
            # active against the same booking
            pending_paybill = Payment.objects.filter(
                booking_id=booking.id,
                method=Payment.Method.MPESA,
                mpesa_channel=Payment.MpesaChannel.PAYBILL,
                status=Payment.Status.PENDING
            ).exists()

            if pending_paybill:
                raise ValidationError({
                    "payment": (
                        "A PayBill payment is already pending "
                        "for this booking."
                    )
                })

            # Reuse one active STK attempt for a booking regardless of which
            # authorized actor initiated it. This prevents two concurrent users
            # from creating two charges against the same outstanding balance.
            existing = (
                Payment.objects.select_for_update()
                .filter(
                    booking_id=booking.id,
                    method=Payment.Method.MPESA,
                    mpesa_channel=Payment.MpesaChannel.STK_PUSH,
                    status=Payment.Status.PENDING,
                )
                .order_by("-created_at")
                .first()
            )

            if existing is not None:
                age = timezone.now() - existing.created_at
                retry_window = MpesaPaymentService._pending_retry_window()

                if age < retry_window:
                    # A recent attempt is still considered active. Reuse it so
                    # repeated button clicks cannot create duplicate STK pushes.
                    return existing, False

                # The previous attempt has been pending beyond the retry window.
                # Do not return it as the current attempt; create a fresh Payment
                # record below. The old record remains pending because a very late
                # provider callback must still be allowed to reconcile it safely.
                existing.provider_result_description = (
                    "Previous STK attempt exceeded the retry window; "
                    "a new payment attempt was created."
                )
                existing.save(
                    update_fields=["provider_result_description", "updated_at"]
                )

            # Keep the existing PaymentService validation and authorization logic.
            payment = PaymentService.create_payment(
                booking_id=booking.id,
                amount=amount,
                method=Payment.Method.MPESA,
                recorded_by=recorded_by,
                allow_customer=True,
                allow_guest=allow_guest,
            )

            payment.phone_number = normalized_phone
            payment.mpesa_channel = Payment.MpesaChannel.STK_PUSH
            payment.save(update_fields=["phone_number","mpesa_channel", "updated_at"])

            return payment, True

    @staticmethod
    def reconcile_pending_payment(payment):
        """
        Reconcile an existing pending STK attempt with Daraja.

        Returns one of:
          - "failed": Daraja has returned a terminal non-zero ResultCode and
            the local payment was marked failed.
          - "pending": the request is still active/unknown, or a success query
            has no callback metadata yet. No new STK is created.
        """
        if payment.status != Payment.Status.PENDING:
            return "pending"

        if not payment.checkout_request_id:
            # Keep the original failure reason: it is the evidence needed to
            # reconcile this attempt manually.
            if not payment.provider_result_description:
                payment.provider_result_description = (
                    "The STK Push outcome is unknown and no CheckoutRequestID "
                    "is stored. Manual reconciliation is required."
                )
                payment.save(
                    update_fields=["provider_result_description", "updated_at"]
                )
            return "pending"

        try:
            # The registry adapter intentionally remains focused on initiation;
            # reconcile through the concrete Daraja client for the query endpoint.
            query_result = MpesaClient.query_stk_push(
                checkout_request_id=payment.checkout_request_id
            )
        except MpesaOutcomeUnknownError as exc:
            payment.provider_result_description = str(exc)[:255]
            payment.save(update_fields=["provider_result_description", "updated_at"])
            return "pending"
        except MpesaRejectedError as exc:
            # A definitive failure to query the request (after token refresh) is
            # safer to surface than silently creating another charge.
            payment.provider_result_description = str(exc)[:255]
            payment.save(update_fields=["provider_result_description", "updated_at"])
            return "pending"
        except MpesaError as exc:
            payment.provider_result_description = str(exc)[:255]
            payment.save(update_fields=["provider_result_description", "updated_at"])
            return "pending"

        result_code = query_result.get("ResultCode")
        result_description = str(
            query_result.get("ResultDesc")
            or query_result.get("ResponseDescription")
            or "STK Query returned no final transaction result."
        )[:255]

        payment.provider_result_code = str(result_code)[:20] if result_code is not None else ""
        payment.provider_result_description = result_description
        payment.merchant_request_id = str(
            query_result.get("MerchantRequestID") or payment.merchant_request_id or ""
        )[:100]
        payment.save(update_fields=[
            "provider_result_code",
            "provider_result_description",
            "merchant_request_id",
            "updated_at",
        ])

        # A query ResultCode of 0 confirms the request was processed by M-Pesa,
        # but the callback is still the source of receipt/amount/phone metadata.
        # Do not mark the payment successful without that verified callback.
        if str(result_code) == "0":
            return "pending"

        # Daraja can return 499 while an stk transaction is still being processed
        # This is not a terminal failure
        if str(result_code) == "4999":
            return "pending"

        # Other non-zero query result codes are treated as terminal failures.
        if result_code is not None:
            PaymentService.mark_provider_payment_failed(
                payment_id=payment.pk,
                description=result_description,
            )
            return "failed"

        return "pending"

    @staticmethod
    def initiate_payment(
        *, booking_id, amount, phone_number, recorded_by, allow_guest=False
    ):
        normalized_phone = MpesaPaymentService._normalize_phone(phone_number)
        payment, created = MpesaPaymentService._get_or_create_pending_payment(
            booking_id=booking_id,
            amount=amount,
            phone_number=normalized_phone,
            recorded_by=recorded_by,
            allow_guest=allow_guest,
        )

        if not created:
            # Never send a second STK while one is active. First reconcile the
            # existing checkout request; only a definitive provider failure frees
            # the booking for a new attempt.
            reconciliation = MpesaPaymentService.reconcile_pending_payment(payment)
            if reconciliation != "failed":
                return payment

            payment, created = MpesaPaymentService._get_or_create_pending_payment(
                booking_id=booking_id,
                amount=amount,
                phone_number=normalized_phone,
                recorded_by=recorded_by,
                allow_guest=allow_guest,
            )

        provider = payment_provider_registry.get_provider("daraja")
        request = PaymentInitiationRequest(
            payment_id=payment.pk,
            amount=payment.amount,
            currency=payment.currency,
            method=payment.method,
            phone_number=payment.phone_number,
        )

        try:
            result = provider.initiate(request)
        except MpesaRejectedError as exc:
            PaymentService.mark_provider_payment_failed(
                payment_id=payment.pk,
                description=str(exc),
            )
            raise
        except MpesaOutcomeUnknownError as exc:
            # Keep PENDING. A later retry will reconcile the stored
            # CheckoutRequestID instead of generating another STK Push.
            payment.provider_result_description = str(exc)[:255]
            payment.save(update_fields=["provider_result_description", "updated_at"])
            raise
        except MpesaError as exc:
            # Local validation/configuration/provider errors that are not marked
            # as outcome-unknown cannot safely leave an active payment pending.
            PaymentService.mark_provider_payment_failed(
                payment_id=payment.pk,
                description=str(exc),
            )
            raise

        payment.checkout_request_id = result.provider_reference
        payment.merchant_request_id = result.merchant_reference
        payment.provider_result_code = result.result_code
        payment.provider_result_description = result.description
        payment.save(update_fields=[
            "checkout_request_id",
            "merchant_request_id",
            "provider_result_code",
            "provider_result_description",
            "updated_at",
        ])
        return payment

    @staticmethod
    def _callback_items(stk_callback):
        metadata = (stk_callback.get("CallbackMetadata") or {}).get("Item", [])
        return {
            item.get("Name"): item.get("Value")
            for item in metadata
            if isinstance(item, dict) and item.get("Name")
        }

    @staticmethod
    def process_callback(callback_data):
        stk_callback = callback_data.get("Body", {}).get("stkCallback", {})
        checkout_id = stk_callback.get("CheckoutRequestID")
        merchant_id = stk_callback.get("MerchantRequestID")
        result_code = stk_callback.get("ResultCode")
        result_description = str(stk_callback.get("ResultDesc", ""))[:255]

        if not checkout_id or result_code is None:
            logger.warning("Received an incomplete M-Pesa callback.")
            return False

        initial_payment = (
            Payment.objects.filter(
                checkout_request_id=checkout_id,
                method=Payment.Method.MPESA,
            )
            .only("pk", "booking_id")
            .first()
        )
        if initial_payment is None:
            logger.warning("M-Pesa callback has an unknown checkout request ID.")
            return False

        with transaction.atomic():
            try:
                booking = get_booking_for_update(booking_id=initial_payment.booking_id)
            except BookingInterfaceError:
                logger.error(
                    "Booking %s not found during M-Pesa callback",
                    initial_payment.booking_id,
                )
                return False

            payment = Payment.objects.select_for_update().get(pk=initial_payment.pk)

            if payment.status != Payment.Status.PENDING:
                if (
                    payment.status == Payment.Status.FAILED
                    and str(result_code) == "0"
                ):
                    # Safaricom reports money was taken for an attempt we had
                    # already closed as failed (for example after a status
                    # query). Never reopen it automatically: flag it for a
                    # human to reconcile or refund.
                    items = MpesaPaymentService._callback_items(stk_callback)
                    logger.error(
                        "Late successful M-Pesa callback for failed payment %s "
                        "(receipt %s). Manual reconciliation required.",
                        payment.pk,
                        items.get("MpesaReceiptNumber"),
                    )
                    payment.callback_received_at = timezone.now()
                    payment.provider_result_description = (
                        "Late successful callback received after this payment "
                        "was marked failed (receipt "
                        f"{items.get('MpesaReceiptNumber') or 'unknown'}); "
                        "manual reconciliation required."
                    )
                    payment.save(update_fields=[
                        "callback_received_at",
                        "provider_result_description",
                        "updated_at",
                    ])
                    return False
                return True

            if (
                payment.merchant_request_id
                and merchant_id
                and payment.merchant_request_id != merchant_id
            ):
                logger.warning(
                    "M-Pesa callback merchant ID mismatch for payment %s.",
                    payment.pk,
                )
                return False

            payment.callback_received_at = timezone.now()
            payment.provider_result_code = str(result_code)[:20]
            payment.provider_result_description = result_description

            if str(result_code) != "0":
                payment.status = Payment.Status.FAILED
                payment.save(update_fields=[
                    "status",
                    "callback_received_at",
                    "provider_result_code",
                    "provider_result_description",
                    "updated_at",
                ])
                EventsInterface.publish(PaymentFailed(
                    payment_id=payment.pk,
                    booking_id=booking.id,
                    customer_id=booking.customer_id,
                    guest_customer_id=booking.guest_customer_id,
                    amount=payment.amount,
                ))
                return True

            metadata = stk_callback.get("CallbackMetadata", {}).get("Item", [])
            items = {
                item.get("Name"): item.get("Value")
                for item in metadata
                if isinstance(item, dict) and item.get("Name")
            }
            amount = items.get("Amount")
            receipt = items.get("MpesaReceiptNumber")
            callback_phone = items.get("PhoneNumber")

            if amount is None or not receipt or callback_phone is None:
                payment.provider_result_description = (
                    "Successful callback missing required payment metadata; "
                    "manual reconciliation required."
                )
                payment.save(update_fields=[
                    "callback_received_at",
                    "provider_result_code",
                    "provider_result_description",
                    "updated_at",
                ])
                return False

            try:
                callback_amount = Decimal(str(amount))
                expected_amount = Decimal(payment.amount)
            except (ArithmeticError, ValueError, TypeError):
                payment.provider_result_description = (
                    "Callback amount could not be validated; manual reconciliation required."
                )
                payment.save(update_fields=[
                    "callback_received_at",
                    "provider_result_code",
                    "provider_result_description",
                    "updated_at",
                ])
                return False

            if callback_amount != expected_amount:
                payment.provider_result_description = (
                    "Callback amount mismatch; manual reconciliation required."
                )
                payment.save(update_fields=[
                    "callback_received_at",
                    "provider_result_code",
                    "provider_result_description",
                    "updated_at",
                ])
                return False

            try:
                normalized_phone = MpesaPaymentService._normalize_phone(callback_phone)
                expected_phone = MpesaPaymentService._normalize_phone(payment.phone_number)
            except MpesaError as exc:
                payment.provider_result_description = str(exc)[:255]
                payment.save(update_fields=[
                    "callback_received_at",
                    "provider_result_code",
                    "provider_result_description",
                    "updated_at",
                ])
                return False

            if normalized_phone != expected_phone:
                payment.provider_result_description = (
                    "Callback phone mismatch; manual reconciliation required."
                )
                payment.save(update_fields=[
                    "callback_received_at",
                    "provider_result_code",
                    "provider_result_description",
                    "updated_at",
                ])
                return False

            duplicate_receipt = (
                Payment.objects.filter(
                    method=Payment.Method.MPESA,
                    mpesa_receipt_number=receipt,
                )
                .exclude(pk=payment.pk)
                .exists()
            )
            if duplicate_receipt:
                logger.warning(
                    "Duplicate M-Pesa receipt received for payment %s.",
                    payment.pk,
                )
                return False

            outstanding = get_outstanding_amount(booking=booking)
            if payment.amount > outstanding:
                payment.provider_result_description = (
                    "Payment received but booking balance conflicts; "
                    "manual reconciliation required."
                )
                payment.save(update_fields=[
                    "callback_received_at",
                    "provider_result_code",
                    "provider_result_description",
                    "updated_at",
                ])
                return False

            payment.mpesa_receipt_number = str(receipt)[:30]
            payment.transaction_reference = str(receipt)[:30]
            payment.status = Payment.Status.SUCCEEDED
            payment.save(update_fields=[
                "status",
                "mpesa_receipt_number",
                "transaction_reference",
                "callback_received_at",
                "provider_result_code",
                "provider_result_description",
                "updated_at",
            ])
            EventsInterface.publish(PaymentSucceeded(
                payment_id=payment.pk,
                booking_id=booking.id,
                customer_id=booking.customer_id,
                guest_customer_id=booking.guest_customer_id,
                amount=payment.amount,
            ))
            return True


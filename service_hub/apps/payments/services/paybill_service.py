import uuid
from decimal import Decimal, InvalidOperation

import logging

from django.utils import timezone
from apps.events.interfaces import EventsInterface, PaymentSucceeded

from apps.payments.services.balances import get_outstanding_amount
from apps.bookings.interfaces import (
    BookingInterfaceError,
    get_booking_for_update
)

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.payments.models import Payment
from apps.payments.providers.mpesa import MpesaClient, MpesaError
from apps.payments.services.payment_service import PaymentService

logger = logging.getLogger(__name__)

class PayBillPaymentService:

    @staticmethod
    def _generate_account_reference():
        """Generate a unique customer-entered PayBill account reference"""
        for _ in range(10):
            reference = f"SH-{uuid.uuid4().hex[:12].upper()}"

            if not Payment.objects.filter(
                account_reference=reference
            ).exists():
                return reference

        raise RuntimeError(
            "Unable to generate a unique PayBill account reference."
        )

    @staticmethod
    def _validate_amount(amount):
        """M-Pesa PayBill collections use whole KES amounts"""
        try:
            amount = Decimal(str(amount))

        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError({
                "amount": "Enter a valid payment amount."
            })

        if not amount.is_finite() or amount <= 0:
            raise ValidationError({
                "amount": "Payment amount must be greater than zero."
            })

        if amount != amount.quantize(Decimal("1")):
            raise ValidationError({
                "amount": (
                    "M-Pesa PayBill payment must use whole KES amounts"
                )
            })
        return amount

    @staticmethod
    @transaction.atomic
    def create_payment_attempt(
            *,
            booking_id,
            amount,
            recorded_by,
            allow_guest=False
    ):
        """
        Create or retrieve a pending paybill payment attempt.
        No Daraja transaction is initiated yet
        The customer receives the account reference and uses it when making manual Paybill payments
        """
        amount = PayBillPaymentService._validate_amount(amount)

        # Lock the booking to prevent Concurrent payment attempts
        # from being created against the same outstanding balance

        booking = PaymentService._get_locked_booking(booking_id)

        # Reuse an existing pending Paybill attempt
        existing = (
            Payment.objects.select_for_update()
            .filter(
                booking_id=booking.id,
                method=Payment.Method.MPESA,
                mpesa_channel=Payment.MpesaChannel.PAYBILL,
                status=Payment.Status.PENDING
            )
            .order_by("-created_at")
            .first()
        )
        if existing:
            if existing.amount != amount:
                raise ValidationError({
                    "amount": (
                        "A pending PayBill payment already exists"
                        " for this booking with a different amount."
                    )
                })
            return existing
        # Do not allow a PayBill attempt to coexist with a pending stk Push for the same booking.

        pending_stk = Payment.objects.filter(
            booking_id=booking.id,
            method=Payment.Method.MPESA,
            mpesa_channel=Payment.MpesaChannel.STK_PUSH,
            status=Payment.Status.PENDING
        ).exists()
        if pending_stk:
            raise ValidationError({
                "payment": (
                    "An STK Push payment is already pending "
                    "for this booking."
                )
            })

        # Use the existing PaymentService for all booking,
        # authorization and outstanding-balance validation

        payment = PaymentService.create_payment(
            booking_id=booking.id,
            amount=amount,
            method=Payment.Method.MPESA,
            recorded_by=recorded_by,
            allow_customer=True,
            allow_guest=allow_guest
        )

        payment.mpesa_channel = Payment.MpesaChannel.PAYBILL
        payment.account_reference = (
            PayBillPaymentService._generate_account_reference()
        )

        payment.save(
            update_fields=[
                "mpesa_channel",
                "account_reference",
                "updated_at"
            ]
        )
        return payment


    @staticmethod
    def _get_validated_callback_payment(callback_data):
        """
        Validate the common C2B callback fields and locate the
        corresponding pending PayBill payment.
        """
        required_fields = (
            "BusinessShortCode",
            "BillRefNumber",
            "TransAmount",
        )

        if not isinstance(callback_data, dict):
            return None

        if any(
            callback_data.get(field) in (None, "")
            for field in required_fields
        ):
            logger.warning("Incomplete M-Pesa C2B callback.")
            return None

        expected_shortcode = MpesaClient.c2b_shortcode()
        received_shortcode = str(
            callback_data["BusinessShortCode"]
        )

        if not expected_shortcode or received_shortcode != expected_shortcode:
            logger.warning("M-Pesa C2B shortcode mismatch.")
            return None

        account_reference = str(
            callback_data["BillRefNumber"]
        ).strip().upper()

        try:
            amount = PayBillPaymentService._validate_amount(
                callback_data["TransAmount"]
            )
        except ValidationError:
            logger.warning("Invalid amount in M-Pesa C2B callback.")
            return None

        payment = Payment.objects.filter(
            method=Payment.Method.MPESA,
            mpesa_channel=Payment.MpesaChannel.PAYBILL,
            account_reference=account_reference,
        ).first()

        if payment is None:
            logger.warning(
                "Unknown PayBill account reference: %s",
                account_reference,
            )
            return None

        if payment.amount != amount:
            logger.warning(
                "PayBill amount mismatch for payment %s.",
                payment.pk,
            )
            return None

        return payment

    @staticmethod
    def validate_callback(callback_data):
        """
        Validate a C2B payment before Safaricom accepts it.

        Returns True when the reference identifies a valid pending
        PayBill payment with the expected amount and shortcode.
        """
        payment = PayBillPaymentService._get_validated_callback_payment(
            callback_data
        )

        return (
            payment is not None
            and payment.status == Payment.Status.PENDING
        )

    @staticmethod
    @transaction.atomic
    def process_confirmation(callback_data):
        """
        Process a successful M-Pesa C2B confirmation.

        The transaction receipt is used as the unique payment reference.
        Repeated callbacks for the same successful payment are idempotent.
        """
        payment = PayBillPaymentService._get_validated_callback_payment(
            callback_data
        )

        if payment is None:
            return False

        receipt = str(callback_data.get("TransID", "")).strip()

        if not receipt:
            logger.warning("C2B confirmation is missing TransID.")
            return False

        if len(receipt) > 30:
            logger.warning("C2B receipt exceeds the supported length.")
            return False

        try:
            booking = get_booking_for_update(
                booking_id=payment.booking_id
            )
        except BookingInterfaceError:
            logger.exception(
                "Booking %s not found during PayBill confirmation.",
                payment.booking_id,
            )
            return False

        payment = Payment.objects.select_for_update().get(
            pk=payment.pk
        )

        # Safaricom may retry confirmation callbacks.
        if payment.status == Payment.Status.SUCCEEDED:
            return payment.mpesa_receipt_number == receipt

        if payment.status != Payment.Status.PENDING:
            logger.warning(
                "PayBill confirmation received for non-pending payment %s.",
                payment.pk,
            )
            return False

        duplicate_receipt = Payment.objects.filter(
            method=Payment.Method.MPESA,
            mpesa_receipt_number=receipt,
        ).exclude(pk=payment.pk).exists()

        if duplicate_receipt:
            logger.warning(
                "Duplicate M-Pesa receipt %s received.",
                receipt,
            )
            return False

        outstanding = get_outstanding_amount(booking=booking)

        if payment.amount > outstanding:
            payment.provider_result_description = (
                "PayBill payment received but booking balance conflicts; "
                "manual reconciliation required."
            )
            payment.callback_received_at = timezone.now()
            payment.save(update_fields=[
                "provider_result_description",
                "callback_received_at",
                "updated_at",
            ])
            return False

        phone_number = ""

        try:
            phone_number = MpesaClient.normalize_phone_number(
                callback_data.get("MSISDN", "")
            )
        except MpesaError:
            pass

        payment.status = Payment.Status.SUCCEEDED
        payment.mpesa_receipt_number = receipt
        payment.transaction_reference = receipt
        payment.phone_number = phone_number
        payment.callback_received_at = timezone.now()
        payment.provider_result_code = "0"
        payment.provider_result_description = (
            "PayBill payment confirmed by M-Pesa."
        )

        payment.save(update_fields=[
            "status",
            "mpesa_receipt_number",
            "transaction_reference",
            "phone_number",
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

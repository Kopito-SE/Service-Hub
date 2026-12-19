import uuid
from decimal import Decimal, InvalidOperation

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.payments.models import Payments
from apps.payments.services.payment_service import PaymentService

class PayBillPaymentService:

    @staticmethod
    def _generate_account_reference():
        """Generate a unique customer-entered PayBill account reference"""
        return f"SH-{uuid.uuid4().hex[:4].upper()}"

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
            ethod=Payment.Method.MPESA,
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


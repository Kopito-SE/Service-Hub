from dataclasses import dataclass
from decimal import Decimal

from datetime import datetime

from rest_framework.exceptions import ValidationError
from apps.bookings.interfaces import (
    BookingInterfaceError,
    get_booking
)

from apps.payments.models import Payment
from apps.payments.providers.mpesa import (
    MpesaError,
    MpesaOutcomeUnknownError,
    MpesaClient
)

from apps.payments.services.payment_service import PaymentService
from apps.payments.services.mpesa_service import MpesaPaymentService

from apps.payments.services.paybill_service import PayBillPaymentService

class PaymentInterfaceError(Exception):
    """Raised when a payment operation fails through the public interface."""

    def __init__(self, message="", *, outcome_unknown=False):
        super().__init__(message)
        self.outcome_unknown = outcome_unknown


def _flatten_detail(detail):
    """Turn a DRF ValidationError detail (dict/list/str) into plain text."""
    if isinstance(detail, dict):
        parts = [_flatten_detail(value) for value in detail.values()]
    elif isinstance(detail, (list, tuple)):
        parts = [_flatten_detail(value) for value in detail]
    else:
        return str(detail)
    return " ".join(part for part in parts if part)


def _validation_message(exc):
    return _flatten_detail(getattr(exc, "detail", exc)) or "Payment failed."

@dataclass(frozen=True)
class PaymentDTO:
    id: int
    booking_id: int
    amount: Decimal
    status: str
    method: str

    mpesa_channel: str = ""
    account_reference: str = ""
    paybill_number: str = ""

    #receipt Information
    currency: str = "KES"
    transaction_reference: str = ""
    mpesa_receipt_number: str = ""
    paid_at: datetime | None = None
    created_at: datetime | None = None

@dataclass(frozen=True)
class PaymentSummaryDTO:
    booking_id: int
    booking_price: Decimal
    net_paid: Decimal
    outstanding_balance: Decimal

@dataclass(frozen=True)
class PaymentReceiptDTO:
    """
    Read-only payment information required  when issuing a booking receipt.
    """
    id: int
    booking_id: int
    amount: Decimal
    currency: str
    method: str
    status: str
    transaction_reference: str
    mpesa_receipt_number: str
    mpesa_channel: str
    account_reference: str
    phone_number: str
    paid_at: datetime | None

def _to_payment_dto(payment):
    mpesa_channel = payment.mpesa_channel or ""

    account_reference = ""
    paybill_number = ""

    if mpesa_channel == Payment.MpesaChannel.PAYBILL:
        account_reference = payment.account_reference or ""
        paybill_number = MpesaClient.c2b_shortcode()

    # Only successful payments should expose a payment completion time.
    paid_at = None

    if payment.status == Payment.Status.SUCCEEDED:
        paid_at = (
            payment.callback_received_at
            or payment.updated_at
        )

    return PaymentDTO(
        id=payment.pk,
        booking_id=payment.booking_id,
        amount=payment.amount,
        status=payment.status,
        method=payment.method,
        mpesa_channel=mpesa_channel,
        account_reference=account_reference,
        paybill_number=paybill_number,
        currency=payment.currency,
        transaction_reference=payment.transaction_reference or "",
        mpesa_receipt_number=payment.mpesa_receipt_number or "",
        paid_at=paid_at,
        created_at=payment.created_at
    )

def initiate_payment(
        *,
        booking_id,
        amount,
        method,
        recorded_by
):
    """
    Create a not-M-Pesa payment attempt
    """
    try:
        payment = PaymentService.create_payment(
            booking_id=booking_id,
            amount=amount,
            method=method,
            recorded_by=recorded_by,
            allow_customer=True
        )
    except ValidationError as exc:
        raise PaymentInterfaceError(_validation_message(exc)) from exc

    return _to_payment_dto(payment)

def initiate_mpesa_payment(
        *,
        booking_id,
        amount,
        phone_number,
        recorded_by,
        allow_guest=False
):
    """
    Initiate an M-Pesa STK Push Payment attempt.

    ``allow_guest`` is set only by Checkout after it has verified a guest's
    access token; ``recorded_by`` is then None.
    """
    try:
        payment = MpesaPaymentService.initiate_payment(
            booking_id=booking_id,
            amount=amount,
            phone_number=phone_number,
            recorded_by=recorded_by,
            allow_guest=allow_guest
        )
    except ValidationError as exc:
        raise PaymentInterfaceError(_validation_message(exc)) from exc
    except MpesaOutcomeUnknownError as exc:
        raise PaymentInterfaceError(
            str(exc), outcome_unknown=True
        ) from exc
    except MpesaError as exc:
        # Daraja rejected the request, or it is misconfigured. Surface a
        # clean error instead of letting it become an HTTP 500.
        raise PaymentInterfaceError(str(exc)) from exc

    return _to_payment_dto(payment)

def initiate_paybill_payment(
        *,
        booking_id,
        amount,
        recorded_by,
        allow_guest=False
):
    """
    Create a PayBill payment attempt.
    ''allow_guest'' is enabled only by Checkout after verifying the guest's checkout access token.

    No STK Push request is initiated. The customer receives PayBill payment instructions through the return PaymentDTO
    """
    try:
        payment = PayBillPaymentService.create_payment_attempt(
            booking_id=booking_id,
            amount=amount,
            recorded_by=recorded_by,
            allow_guest=allow_guest
        )

    except ValidationError as exc:
        raise PaymentInterfaceError(
            _validation_message(exc)
        ) from exc

    return _to_payment_dto(payment)

def get_payment(*, payment_id):
    """
    Retrieve a payment as a DTO
    """
    try:
        payment = Payment.objects.get(pk=payment_id)

    except Payment.DoesNotExist as exc:
        raise PaymentInterfaceError(
            f"Payment #{payment_id} does not exist."
        ) from exc

    return _to_payment_dto(payment)

def get_payment_summary(*, booking_id, user):
    """
    Retrieve the payment summary for a booking
    Authorization is performed by the existing PaymentService.
    """
    try:
        booking = get_booking(booking_id=booking_id)

        summary = PaymentService.get_booking_payment_summary(
            booking=booking,
            user=user
        )

    except (BookingInterfaceError, ValidationError) as exc:
        raise PaymentInterfaceError(str(exc)) from exc

    return PaymentSummaryDTO(
        booking_id=summary["booking_id"],
        booking_price=summary["booking_price"],
        net_paid=summary["net_paid"],
        outstanding_balance=summary["outstanding_balance"]
    )

def get_payment_summary_for_checkout(*, booking_id):
    """
    Retrieve payment totals for trusted Checkout settlement.

    This is an internal component operation.
    It must not be exposed through a public API endpoint.
    """
    try:
        summary = (
            PaymentService
            .get_booking_payment_summary_for_internal_settlement(
                booking_id=booking_id
            )
        )
    except ValidationError as exc:
        raise PaymentInterfaceError(str(exc)) from exc

    return PaymentSummaryDTO(
        booking_id=summary["booking_id"],
        booking_price=summary["booking_price"],
        net_paid=summary["net_paid"],
        outstanding_balance=summary["outstanding_balance"]
    )


def is_booking_fully_paid(*, booking_id):
    """
    True when successful payments (net of reversals) cover the booking price.

    Used by Checkout to decide whether a payment that landed just before the
    checkout deadline should still confirm the booking. A missing booking is
    reported as not paid rather than raising.
    """
    try:
        summary = (
            PaymentService
            .get_booking_payment_summary_for_internal_settlement(
                booking_id=booking_id
            )
        )
    except ValidationError:
        return False

    return (
        summary["booking_price"] > 0
        and summary["outstanding_balance"] <= Decimal("0.00")
    )


def has_recent_pending_payment(*, booking_id, since):
    """
    True when a payment for the booking was created at or after ``since`` and
    has not yet reached a final state (an STK prompt may still be in flight).
    """
    return Payment.objects.filter(
        booking_id=booking_id,
        status=Payment.Status.PENDING,
        created_at__gte=since,
    ).exists()

def get_successful_payments_for_receipt(*, booking_id):
    """
    Retrieve all successful payments for a booking.

    This operation is intended for the Receipts component.
    Only succeeded payments are returned.
    """
    payments = Payment.objects.filter(
        booking_id=booking_id,
        status=Payment.Status.SUCCEEDED
    ).order_by("created_at")

    return tuple(
        PaymentReceiptDTO(
            id=payment.pk,
            booking_id=payment.booking_id,
            amount=payment.amount,
            currency=payment.currency,
            method=payment.method,
            status=payment.status,
            transaction_reference=payment.transaction_reference or "",
            mpesa_receipt_number=payment.mpesa_receipt_number or "",
            mpesa_channel=payment.mpesa_channel or "",
            account_reference=payment.account_reference or "",
            phone_number=payment.phone_number or "",
            paid_at=(
                payment.callback_received_at
                or payment.updated_at
            ),
        )
        for payment in payments
    )
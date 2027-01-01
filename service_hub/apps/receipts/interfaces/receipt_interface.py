from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from apps.bookings.interfaces import (
    BookingInterfaceError,
    get_booking
)

from apps.businesses.interfaces.business_interface import (
    BusinessInterface,
    BusinessInterfaceError
)

from apps.checkout.interfaces.checkout_interface import (
    CheckoutInterface,
    get_checkout_for_receipt
)

from apps.customers.interfaces.customer_interface import (
    CustomerInterface,
    CustomerInterfaceError
)

from apps.payments.interfaces.payment_interface import (
    PaymentInterfaceError,
    get_successful_payments_for_receipt
)

from apps.service_catalog.interfaces.service_interface import (
    ServiceInterface,
    ServiceInterfaceError
)

class ReceiptInterfaceError(Exception):
    """Raised when receipt data cannot be retrieved or validated."""

class ReceiptNotReadyError(ReceiptInterfaceError):
    """Raised when the booking has not been fully settled."""

@dataclass(frozen=True)
class ReceiptSourceDTO:
    """Verified information required to create a booking receipt"""
    checkout_id: str
    booking_id: int
    customer_id: int | None
    guest_customer_id: int | None

    customer_name: str
    customer_email: str
    customer_phone: str

    business_name: str
    service_name: str

    appointment_start: datetime
    appointment_end: datetime

    amount_paid: Decimal
    currency: str
    payment_method: str
    payment_details: tuple[dict, ...]
    mpesa_receipt_number: str
    paid_at: datetime

def get_receipt_source_data(
        *,
        checkout_id,
        user=None,
        guest_access_token=None
):
    """
    Retrieve and validate all information required to issue a receipt.

    Registered customer must own the checkout.
    Guests must provide the valid guest checkout token.

    No receipt data is returned unless:
    - Checkout settlement is complete.
    - The booking is confirmed or completed.
    - Successful payments cover the checkout amount.
    """
    try:
        checkout = get_checkout_for_receipt(
            checkout_id=checkout_id,
            user=user,
            guest_access_token=guest_access_token
        )

        booking = get_booking(
            booking_id=checkout.booking_id
        )

        business = BusinessInterface.get_business(
            business_id=booking.business_id
        )

        service = ServiceInterface.get_service(
            service_id=booking.service_id
        )

        payments = get_successful_payments_for_receipt(
            booking_id=booking.id
        )

    except (
        CheckoutInterfaceError,
        BookingInterfaceError,
        BusinessInterfaceError,
        ServiceInterfaceError,
        PaymentInterfaceError
    ) as exc:
        raise ReceiptInterfaceError(str(exc)) from exc

    if booking.status not in ("confirmed", "completed"):
        raise ReceiptNotReadyError(
            "The booking is not confirmed. A receipt cannot be issued yet."
        )

    if not payments:
        raise ReceiptNotReadyError(
            "No  successful payments were found for this booking."
        )

    amount_paid = sum(
        (payment.amount for payment in payments),
        Decimal("0.00")
    )

    if amount_paid < checkout.amount_due:
        raise ReceiptNotReadyError(
            "Successful payments do not cover the checkout amount."
        )

    payment_currencies = {
        payment.currency for payment in payments
    }

    if payment_currencies != {checkout.currency}:
        raise ReceiptNotReadyError(
            "Payment currency does not match the checkout currency."
        )

    # Guest customer details come from the Customer Component.
    if checkout.guest_customer_id is not None:
        try:
            customer = CustomerInterface.get_customer(
                customer_id=checkout.guest_customer_id
            )

        except CustomerInterfaceError as exc:
            raise ReceiptInterfaceError(
                str(exc)
            ) from exc

        customer_name = customer.full_name
        customer_email = customer.email
        customer_phone = customer.phone_number

    # Registered customer details come from the authenticated user.
    else:
        if user is None or not getattr(user, "is_authenticated", False):
            raise ReceiptInterfaceError(
                "Authenticated customer information is required."
            )

        if user.pk != checkout.customer_id:
            raise ReceiptInterfaceError(
                "The authenticated user does not own this checkout."
            )

        customer_name = (
            user.get_full_name().strip()
            if hasattr(user, "get_full_name")
            else ""
        ) or getattr(user, "username", "Customer")

        customer_email = getattr(user, "email", "") or ""
        customer_phone = ""

    # Use the payment phone as a fallback for registered customers.
    if not customer_phone:
        customer_name = next(
            (
                payment.phone_number
                for payment in payments
                if payment.phone_number
            ),
            "",
        )

    methods = {
        payment.method for payment in payments
    }

    payment_method = (
        next(iter(methods))
        if len(methods) == 1
        else "multiple"
    )

    payment_details = tuple(
        {
            "payment_id": payment.id,
            "amount": str(payment.amount),
            "currency": payment.currency,
            "method": payment.method,
            "mpesa_channel": payment.mpesa_channel,
            "transaction_reference": payment.transaction_reference,
            "mpesa_receipt_number": payment.mpesa_receipt_number,
            "account_reference": payment.account_reference,
            "phone_number": payment.phone_number,
            "paid_at": (
                payment.paid_at.isoformat()
                if payment.paid_at
                else None
            ),
        }
        for payment in payments
    )
    mpesa_receipts = [
        payment.mpesa_receipt_number
        for payment in payments
        if payment.mpesa_receipt_number
    ]

    paid_at_values = [
        payment.paid_at
        for payment in payments
        if payment.paid_at is not None
    ]

    if not paid_at_values:
        raise ReceiptNotReadyError(
            "Payment completion timestamps are unavailable."
        )

    return ReceiptSourceDTO(
        checkout_id=checkout.checkout_id,
        booking_id=booking.id,
        customer_id=checkout.customer_id,
        guest_customer_id=checkout.guest_customer_id,
        customer_name=customer_name,
        customer_email=customer_email,
        customer_phone=customer_phone,
        business_name=business.name,
        service_name=service.name,
        appointment_start=booking.start_time,
        appointment_end=booking.end_time,
        amount_paid=amount_paid,
        currency=checkout.currency,
        payment_method=payment_method,
        payment_details=payment_details,
        mpesa_receipt_number=", ".join(mpesa_receipts),
        paid_at=max(paid_at_values)
    )
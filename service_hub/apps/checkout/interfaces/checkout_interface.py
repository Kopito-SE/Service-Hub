from dataclasses import dataclass
from decimal import Decimal
from django.db import transaction

from apps.checkout.models import Checkout
from apps.bookings.interfaces import BookingInterfaceError
from apps.payments.interfaces.payment_interface import (
    PaymentInterfaceError,
    get_payment_summary_for_checkout
)

class CheckoutInterfaceError(Exception):
    """Raised when a checkout operation cannot be performed through the public interface."""


class CheckoutNotFoundError(CheckoutInterfaceError):
    """The booking has no checkout session (for example a manually recorded payment)."""


@dataclass(frozen=True)
class CheckoutSummaryDTO:
    checkout_id: str
    booking_id: int
    status: str
    amount_due: Decimal
    net_paid: Decimal
    outstanding_balance: Decimal


def refresh_checkout_status_from_event(*, booking_id, user=None):
    """Refresh checkout settlement status from a payment event.

    Part of the Checkout public interface. Event-driven settlement should
    depend on this interface, not on SettlementService directly.

    The implementation resolves the checkout from the booking_id and delegates
    to SettlementService for the actual settlement calculation.

    Args:
        booking_id: The booking identifier from the PaymentSucceeded event.
        user: The user identifier resolved from the event (customer_id or
              guest_customer_id equivalent).

    Returns:
        CheckoutSummaryDTO with the updated settlement state.

    Raises:
        CheckoutNotFoundError: If the booking has no checkout (a subclass of
            CheckoutInterfaceError).
        CheckoutInterfaceError: If settlement fails.
        ValidationError: If the payment summary cannot be retrieved or
            validation fails.
    """
    with transaction.atomic():
        try:
            checkout = (
                Checkout.objects.select_for_update()
                .get(booking_id=booking_id)
            )
        except Checkout.DoesNotExist:
            raise CheckoutNotFoundError(
                f"Checkout for booking #{booking_id} does not exist."
            )

    # Delegate to the internal SettlementService for settlement calculation.
    # The interface absorbs the concrete service dependency so that consumers
    # depend on the Checkout interface contract, not on SettlementService.
    from apps.checkout.services.settlement_service import SettlementService

    try:
        updated_checkout = SettlementService.refresh_checkout_status(
            checkout_id=checkout.id,
            user=user,
        )
    except Exception as exc:
        # Wrap service-level errors through the interface error contract.
        if isinstance(exc, CheckoutInterfaceError):
            raise
        raise CheckoutInterfaceError(
            f"Settlement failed for checkout #{checkout.id}: {exc}"
        ) from exc

    try:
        summary = get_payment_summary_for_checkout(
            booking_id=booking_id
        )

    except PaymentInterfaceError as exc:
        raise CheckoutInterfaceError(
            f"Could not retrieve payment summary for booking #{booking_id}: {exc}"
        ) from exc

    # Return a read-only summary DTO rather than the model instance.
    return CheckoutSummaryDTO(
        checkout_id=str(updated_checkout.id),
        booking_id=updated_checkout.booking_id,
        status=updated_checkout.status,
        amount_due=summary.booking_price,
        net_paid=summary.net_paid,
        outstanding_balance=summary.outstanding_balance
    )
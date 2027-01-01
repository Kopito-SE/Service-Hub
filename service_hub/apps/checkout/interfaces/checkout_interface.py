from dataclasses import dataclass
from decimal import Decimal
from django.db import transaction

from apps.checkout.models import Checkout
from apps.bookings.interfaces import BookingInterfaceError
from apps.payments.interfaces.payment_interface import (
    PaymentInterfaceError,
    get_payment_summary_for_checkout
)

from apps.checkout.services.checkout_service import CheckoutService

class CheckoutInterfaceError(Exception):
    """Raised when a checkout operation cannot be performed through the public interface."""

class CheckoutNotFoundError(CheckoutInterfaceError):
    """The booking has no checkout session (for example a manually recorded payment)."""

class CheckoutNotSettledError(CheckoutInterfaceError):
    """The checkout has not completed payment settlement."""

@dataclass(frozen=True)
class CheckoutSummaryDTO:
    checkout_id: str
    booking_id: int
    status: str
    amount_due: Decimal
    net_paid: Decimal
    outstanding_balance: Decimal

@dataclass(frozen=True)
class CheckoutReceiptDTO:
    checkout_id: str
    booking_id: int
    customer_id: int | None
    guest_customer_id: int | None
    status: str
    amount_due: Decimal
    currency: str
    completed_at: object | None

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

def get_checkout_for_receipt(
        *,
        checkout_id,
        user=None,
        guest_access_token=None
):
    """
    Retrieve a completed checkout for receipt generation.

    Authenticated customers must own the checkout.
    Guest must provide the valid guest checkout access token.

    Returns:
         CheckoutReceiptDTO

    Raises:
        CheckoutNotFoundError
        CheckoutNotSettledError
        CheckoutInterfaceError
    """
    # Guest access
    if guest_access_token is not None:
        if user is not None and getattr(user, "is_authenticated", False):
            raise CheckoutInterfaceError(
                "Use either authenticated access or guest access."
            )
        try:
            checkout = CheckoutService.verify_guest_access(
                checkout_id=checkout_id,
                access_token=guest_access_token
            )
        except Exception as exc:
            raise CheckoutNotFoundError(
                "Checkout session could not be found."
            ) from exc

    # Authenticated customer access
    else:
        if not user or not getattr(user, "is_authenticated", False):
            raise CheckoutInterfaceError(
                "Authenticated or guest checkout access is required."
            )

        try:
            checkout = Checkout.objects.get(
                pk=checkout_id,
                customer_id=user.pk,
                guest_customer_id__isnull=True
            )
        except Checkout.DoesNotExist as exc:
            raise CheckoutNotFoundError(
                "Checkout session could not be found."
            ) from exc

    # A receipt must never be issued for an unsettled checkout.
    if checkout.status != Checkout.Status.COMPLETED:
        raise CheckoutNotSettledError(
            "A receipt is only available after successful payment settlement."
        )

    return CheckoutReceiptDTO(
        checkout_id=str(checkout.id),
        booking_id=checkout.booking_id,
        customer_id=checkout.customer_id,
        guest_customer_id=checkout.guest_customer_id,
        status=checkout.status,
        amount_due=checkout.amount_due,
        currency=checkout.currency,
        completed_at=checkout.completed_at
    )

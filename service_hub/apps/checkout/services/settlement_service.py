from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from apps.bookings.interfaces import (
    BookingInterfaceError,
    confirm_booking,
    expire_pending_booking
)
from apps.checkout.models import Checkout
from apps.payments.interfaces.payment_interface import (
    PaymentInterfaceError,
    get_payment_summary_for_checkout,
    is_booking_fully_paid,
)


class SettlementService:

    @staticmethod
    @transaction.atomic
    def refresh_checkout_status(*, checkout_id, user=None):
        """
        Recalculate Checkout settlement using Payments as the
        source of truth for successful payments and reversals.

        ``user`` is accepted for compatibility with event-driven callers but
        is not needed: settlement is a trusted internal operation and the
        Payments summary it uses performs no per-user authorization.
        """

        try:
            checkout = (
                Checkout.objects
                .select_for_update()
                .get(pk=checkout_id)
            )
        except Checkout.DoesNotExist as exc:
            raise ValidationError(
                "Checkout session could not be found."
            ) from exc

        # Terminal states cannot be reused.
        if checkout.status in {
            Checkout.Status.FAILED,
            Checkout.Status.EXPIRED,
            Checkout.Status.CANCELLED,
        }:
            return checkout

        # Completed Checkout is idempotent.
        if checkout.status == Checkout.Status.COMPLETED:
            return checkout

        # Expire the Checkout when its fixed deadline has passed, unless the
        # booking was paid in full. A payment can land just before the
        # deadline and have its event processed just after it; the customer
        # has paid, so settle instead of cancelling their booking.
        if timezone.now() >= checkout.expires_at:
            if not is_booking_fully_paid(booking_id=checkout.booking_id):
                try:
                    expire_pending_booking(
                        booking_id=checkout.booking_id
                    )

                except BookingInterfaceError as exc:
                    raise ValidationError(
                        "Unable to expire the pending booking"
                    ) from exc

                checkout.status = Checkout.Status.EXPIRED
                checkout.save(
                    update_fields=["status", "updated_at"]
                )

                return checkout

        try:
            summary = get_payment_summary_for_checkout(
                booking_id=checkout.booking_id,
            )
        except PaymentInterfaceError as exc:
            raise ValidationError(
                "Unable to retrieve the booking payment summary."
            ) from exc

        # Checkout's amount_due is the amount snapshot taken
        # when the Checkout session was created.
        if summary.booking_price != checkout.amount_due:
            raise ValidationError(
                "Checkout amount does not match the booking price. "
                "Manual reconciliation is required."
            )

        net_paid = summary.net_paid

        if net_paid < Decimal("0.00"):
            raise ValidationError(
                "Net paid amount cannot be negative."
            )

        if net_paid > checkout.amount_due:
            raise ValidationError(
                "The booking has been overpaid. "
                "Manual reconciliation is required."
            )

        outstanding = checkout.amount_due - net_paid

        if outstanding == Decimal("0.00"):
            try:
                confirm_booking(
                    booking_id=checkout.booking_id
                )

            except BookingInterfaceError as exc:
                raise ValidationError(
                    "Payment is settled, but the booking "
                    "could not be confirmed"
                ) from exc

            checkout.status = Checkout.Status.COMPLETED
            checkout.completed_at = timezone.now()

        elif net_paid > Decimal("0.00"):
            checkout.status = Checkout.Status.PARTIALLY_PAID

        else:
            checkout.status = Checkout.Status.PENDING

        checkout.save(
            update_fields=[
                "status",
                "completed_at",
                "updated_at",
            ]
        )

        return checkout

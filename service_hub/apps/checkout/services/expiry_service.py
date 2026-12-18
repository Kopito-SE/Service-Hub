import logging
from datetime import timedelta

from django.utils import timezone

from apps.checkout.models import Checkout
from apps.checkout.services.settlement_service import SettlementService
from apps.payments.interfaces.payment_interface import (
    has_recent_pending_payment,
)

logger = logging.getLogger(__name__)


class CheckoutExpiryService:
    """
    Release the slots held by abandoned checkouts.

    A pending booking reserves its time slot. Checkouts are only re-evaluated
    when a payment event arrives, so a customer who never pays would hold
    that slot forever. This job re-evaluates every checkout that is past its
    deadline; SettlementService expires the booking (releasing the slot)
    unless the booking turns out to be fully paid.
    """

    # An M-Pesa prompt started just before the deadline can still complete a
    # little after it. Give those payments time to land before expiring.
    GRACE_PERIOD = timedelta(minutes=5)

    @staticmethod
    def expire_stale_checkouts(*, limit=100, now=None):
        now = now or timezone.now()
        cutoff = now - CheckoutExpiryService.GRACE_PERIOD

        stale = list(
            Checkout.objects.filter(
                status__in=[
                    Checkout.Status.PENDING,
                    Checkout.Status.PARTIALLY_PAID,
                ],
                expires_at__lte=cutoff,
            )
            .order_by("expires_at")
            .values_list("pk", "booking_id")[:limit]
        )

        summary = {
            "examined": len(stale),
            "expired": 0,
            "completed": 0,
            "skipped": 0,
            "failed": 0,
        }

        for checkout_id, booking_id in stale:
            if has_recent_pending_payment(booking_id=booking_id, since=cutoff):
                summary["skipped"] += 1
                continue

            try:
                checkout = SettlementService.refresh_checkout_status(
                    checkout_id=checkout_id,
                    user=None,
                )
            except Exception:
                logger.exception(
                    "Could not expire checkout %s (booking %s).",
                    checkout_id,
                    booking_id,
                )
                summary["failed"] += 1
                continue

            if checkout.status == Checkout.Status.EXPIRED:
                summary["expired"] += 1
            elif checkout.status == Checkout.Status.COMPLETED:
                summary["completed"] += 1
            else:
                summary["skipped"] += 1

        return summary

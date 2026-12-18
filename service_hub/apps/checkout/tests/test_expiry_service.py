from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.checkout.models import Checkout
from apps.checkout.services.expiry_service import CheckoutExpiryService

BASE = "apps.checkout.services.expiry_service."


def make_checkout(booking_id, *, expires_in_minutes, status=Checkout.Status.PENDING):
    return Checkout.objects.create(
        booking_id=booking_id,
        customer_id=10,
        amount_due=Decimal("100.00"),
        currency="KES",
        status=status,
        expires_at=timezone.now() + timedelta(minutes=expires_in_minutes),
    )


class CheckoutExpiryServiceTests(TestCase):
    @patch(BASE + "has_recent_pending_payment", return_value=False)
    @patch(BASE + "SettlementService.refresh_checkout_status")
    def test_only_checkouts_past_deadline_plus_grace_are_examined(self, refresh, _recent):
        stale = make_checkout(1, expires_in_minutes=-30)
        make_checkout(2, expires_in_minutes=5)        # still within its window
        make_checkout(3, expires_in_minutes=-2)       # past deadline, inside grace
        make_checkout(4, expires_in_minutes=-30, status=Checkout.Status.COMPLETED)
        refresh.return_value = SimpleNamespace(status=Checkout.Status.EXPIRED)

        summary = CheckoutExpiryService.expire_stale_checkouts()

        refresh.assert_called_once_with(checkout_id=stale.pk, user=None)
        self.assertEqual(summary["examined"], 1)
        self.assertEqual(summary["expired"], 1)

    @patch(BASE + "has_recent_pending_payment", return_value=True)
    @patch(BASE + "SettlementService.refresh_checkout_status")
    def test_checkout_with_an_inflight_payment_is_skipped(self, refresh, _recent):
        make_checkout(5, expires_in_minutes=-30)

        summary = CheckoutExpiryService.expire_stale_checkouts()

        refresh.assert_not_called()
        self.assertEqual(summary["skipped"], 1)

    @patch(BASE + "has_recent_pending_payment", return_value=False)
    @patch(BASE + "SettlementService.refresh_checkout_status")
    def test_one_failure_does_not_stop_the_rest(self, refresh, _recent):
        make_checkout(6, expires_in_minutes=-40)
        make_checkout(7, expires_in_minutes=-30)
        refresh.side_effect = [
            RuntimeError("boom"),
            SimpleNamespace(status=Checkout.Status.EXPIRED),
        ]

        summary = CheckoutExpiryService.expire_stale_checkouts()

        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["expired"], 1)

    @patch(BASE + "has_recent_pending_payment", return_value=False)
    @patch(BASE + "SettlementService.refresh_checkout_status")
    def test_a_paid_checkout_that_settles_is_reported_completed(self, refresh, _recent):
        make_checkout(8, expires_in_minutes=-30)
        refresh.return_value = SimpleNamespace(status=Checkout.Status.COMPLETED)

        summary = CheckoutExpiryService.expire_stale_checkouts()

        self.assertEqual(summary["completed"], 1)

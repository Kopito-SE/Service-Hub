from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.checkout.models import Checkout
from apps.checkout.services.settlement_service import SettlementService

BASE = "apps.checkout.services.settlement_service."


class SettlementRegressionTests(TestCase):
    def setUp(self):
        self.checkout = Checkout.objects.create(
            booking_id=301,
            customer_id=25,
            amount_due=Decimal("1500.00"),
            currency="KES",
            status=Checkout.Status.PENDING,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    def summary(self, net_paid):
        return SimpleNamespace(
            booking_id=301,
            booking_price=Decimal("1500.00"),
            net_paid=Decimal(net_paid),
            outstanding_balance=Decimal("1500.00") - Decimal(net_paid),
        )

    @patch(BASE + "get_payment_summary_for_checkout")
    def test_summary_is_requested_with_the_booking_only(self, mock_summary):
        # The real function takes only booking_id; passing user= raised a
        # TypeError in production and no booking was ever confirmed.
        mock_summary.return_value = self.summary("0.00")

        SettlementService.refresh_checkout_status(
            checkout_id=self.checkout.id, user=SimpleNamespace(pk=25)
        )

        mock_summary.assert_called_once_with(booking_id=301)

    @patch(BASE + "confirm_booking")
    @patch(BASE + "get_payment_summary_for_checkout")
    @patch(BASE + "is_booking_fully_paid", return_value=True)
    def test_full_payment_just_before_the_deadline_still_confirms(
        self, _paid, mock_summary, mock_confirm
    ):
        self.checkout.expires_at = timezone.now() - timedelta(seconds=30)
        self.checkout.save(update_fields=["expires_at"])
        mock_summary.return_value = self.summary("1500.00")

        checkout = SettlementService.refresh_checkout_status(
            checkout_id=self.checkout.id, user=None
        )

        self.assertEqual(checkout.status, Checkout.Status.COMPLETED)
        mock_confirm.assert_called_once_with(booking_id=301)

    @patch(BASE + "expire_pending_booking")
    @patch(BASE + "is_booking_fully_paid", return_value=False)
    def test_unpaid_checkout_past_the_deadline_still_expires(self, _paid, mock_expire):
        self.checkout.expires_at = timezone.now() - timedelta(seconds=30)
        self.checkout.save(update_fields=["expires_at"])

        checkout = SettlementService.refresh_checkout_status(
            checkout_id=self.checkout.id, user=None
        )

        self.assertEqual(checkout.status, Checkout.Status.EXPIRED)
        mock_expire.assert_called_once_with(booking_id=301)

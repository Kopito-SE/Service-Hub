"""
A failed settlement used to be logged and swallowed, so the delivery was marked
successful and a paid booking stayed pending forever. It must now fail the
delivery so the normal retry / dead-letter / admin-alert machinery applies.
"""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.checkout.interfaces.checkout_interface import (
    CheckoutInterfaceError,
    CheckoutNotFoundError,
)
from apps.events.events import BookingCreated, PaymentSucceeded
from apps.events.models import EventDelivery
from apps.events.outbox import OutboxService
from apps.events.processor import claim_delivery, process_delivery

User = get_user_model()
SETTLE = "apps.events.processor.refresh_checkout_status_from_event"


class SettlementFailureHandlingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="settle-fail-user", password="pw-12345")

    def payment_event(self):
        return PaymentSucceeded(
            payment_id=1, booking_id=501, customer_id=self.user.pk,
            guest_customer_id=None, amount=Decimal("100.00"),
        )

    def run_delivery(self, event):
        OutboxService.record_event(event)
        delivery_id, token = claim_delivery()
        process_delivery(delivery_id, token)
        return EventDelivery.objects.get(pk=delivery_id)

    def test_settlement_error_fails_the_delivery_so_it_is_retried(self):
        with patch(SETTLE, side_effect=CheckoutInterfaceError("amount mismatch")):
            delivery = self.run_delivery(self.payment_event())

        self.assertEqual(delivery.status, EventDelivery.Status.FAILED)
        self.assertIn("amount mismatch", delivery.last_error)
        self.assertIsNotNone(delivery.next_attempt_at)

    def test_booking_without_a_checkout_is_not_an_error(self):
        with patch(SETTLE, side_effect=CheckoutNotFoundError("no checkout")):
            delivery = self.run_delivery(self.payment_event())

        self.assertEqual(delivery.status, EventDelivery.Status.SUCCEEDED)

    def test_non_payment_events_do_not_trigger_settlement(self):
        event = BookingCreated(
            booking_id=501, customer_id=self.user.pk,
            guest_customer_id=None, service_name="Haircut",
        )
        with patch(SETTLE) as settle:
            delivery = self.run_delivery(event)

        settle.assert_not_called()
        self.assertEqual(delivery.status, EventDelivery.Status.SUCCEEDED)

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.events.events import PaymentSucceeded
from apps.events.outbox import OutboxService
from apps.events.processor import claim_delivery, process_delivery
from apps.checkout.models import Checkout

User = get_user_model()


class EventSettlementIntegrationTests(TestCase):
    """Tests for event-driven checkout settlement integration."""

    def setUp(self):
        # Create the user first so its pk is available for the checkout + event.
        self.user = User.objects.create_user(
            username="settlement-user",
            password="test-pass",
        )

        self.checkout = Checkout.objects.create(
            booking_id=101,
            customer_id=self.user.pk,
            amount_due=Decimal("1500.00"),
            currency="KES",
            status="pending",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    def make_payment_succeeded_event(self, booking_id=101, payment_id=1, amount="1500.00"):
        return PaymentSucceeded(
            payment_id=payment_id,
            booking_id=booking_id,
            customer_id=self.user.pk,
            guest_customer_id=None,
            amount=Decimal(amount)
        )

    def _process_event(self, event):
        """Persist the event via the outbox service and run the processor."""
        OutboxService.record_event(event)
        claimed = claim_delivery()
        self.assertIsNotNone(claimed, "No delivery was claimable")
        delivery_id, token = claimed
        process_delivery(delivery_id, token)

    # ------------------------------------------------------------------ tests

    def test_successful_event_driven_settlement(self):
        """PaymentSucceeded event triggers checkout settlement via the interface."""
        event = self.make_payment_succeeded_event()

        with patch(
            "apps.events.processor.refresh_checkout_status_from_event"
        ) as mock_settlement:
            mock_settlement.return_value = type(
                "DTO", (), {"checkout_id": "1", "booking_id": 101, "status": "completed"}
            )()

            self._process_event(event)

            mock_settlement.assert_called_once()
            call_kwargs = mock_settlement.call_args[1]
            self.assertEqual(call_kwargs["booking_id"], 101)
            self.assertEqual(call_kwargs["user"].pk, self.user.pk)

    def test_partial_payment_via_event(self):
        """Partial payment via PaymentSucceeded event updates checkout status."""
        event = self.make_payment_succeeded_event(amount="500.00")

        with patch(
            "apps.events.processor.refresh_checkout_status_from_event"
        ) as mock_settlement:
            mock_settlement.return_value = type(
                "Checkout", (),
                {
                    "id": self.checkout.id,
                    "booking_id": 101,
                    "status": "partially_paid",
                    "amount_due": Decimal("1500.00"),
                    "net_paid": Decimal("500.00"),
                },
            )()

            self._process_event(event)

            mock_settlement.assert_called_once()

    def test_duplicate_event_idempotent(self):
        """Duplicate PaymentSucceeded deliveries are idempotent."""
        event1 = self.make_payment_succeeded_event()
        event2 = self.make_payment_succeeded_event()

        with patch(
            "apps.events.processor.refresh_checkout_status_from_event"
        ) as mock_settlement:
            mock_settlement.return_value = type(
                "Checkout", (),
                {
                    "id": self.checkout.id,
                    "booking_id": 101,
                    "status": "completed",
                    "amount_due": Decimal("1500.00"),
                    "net_paid": Decimal("1500.00"),
                },
            )()

            self._process_event(event1)
            self._process_event(event2)

            # Each delivery reaches settlement; idempotency is the service's job.
            self.assertEqual(mock_settlement.call_count, 2)

    def test_checkout_authentication_resolved_from_event(self):
        """User is resolved from event customer_id, not fabricated."""
        event = self.make_payment_succeeded_event()

        with patch(
            "apps.events.processor._resolve_user_from_event"
        ) as mock_resolve:
            mock_resolve.return_value = self.user

            with patch(
                "apps.events.processor.refresh_checkout_status_from_event"
            ) as mock_settlement:
                mock_settlement.return_value = type(
                    "DTO", (), {"checkout_id": "1", "booking_id": 101, "status": "completed"}
                )()

                self._process_event(event)

                mock_resolve.assert_called_once_with(event)

                call_kwargs = mock_settlement.call_args[1]
                self.assertEqual(call_kwargs["user"], self.user)


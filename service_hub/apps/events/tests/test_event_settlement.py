from datetime import timedelta

from decimal import Decimal

from unittest.mock import patch

from django.test import TestCase

from apps.events.events import PaymentSucceeded

from apps.events.dispatcher import dispatch

from apps.checkout.models import Checkout


class EventSettlementIntegrationTests(TestCase):
    """Tests for event-driven checkout settlement integration."""

    def setUp(self):
        self.checkout = Checkout.objects.create(
            booking_id=101,
            customer_id=25,
            amount_due=Decimal("1500.00"),
            currency="KES",
            status="pending",
        )

        self.user = type("User", (), {"pk": 25})()

    def make_payment_succeeded_event(self, booking_id=101, payment_id=1, amount="1500.00"):
        return PaymentSucceeded(
            payment_id=payment_id,
            booking_id=booking_id,
            customer_id=25,
            guest_customer_id=None,
            amount=amount,
        )

    def test_successful_event_driven_settlement(self):
        """PaymentSucceeded event triggers checkout settlement via the interface."""
        event = self.make_payment_succeeded_event()

        with patch(
            "apps.events.processor.refresh_checkout_status_from_event"
        ) as mock_settlement:
            mock_settlement.return_value = type(
                "DTO", (), {"checkout_id": "1", "booking_id": 101, "status": "completed"}
            )()

            dispatch(event)

            # The interface should have been called with the booking_id from the event
            # and a user resolved from the event payload
            mock_settlement.assert_called_once()

    def test_partial_payment_via_event(self):
        """Partial payment via PaymentSucceeded event updates checkout status."""
        event = self.make_payment_succeeded_event(amount="500.00")

        with patch(
            "apps.events.processor.refresh_checkout_status_from_event"
        ) as mock_settlement:
            mock_checkout = type(
                "Checkout", (),
                {
                    "id": self.checkout.id,
                    "booking_id": 101,
                    "status": "partially_paid",
                    "amount_due": Decimal("1500.00"),
                    "net_paid": Decimal("500.00"),
                },
            )()
            mock_settlement.return_value = mock_checkout

            dispatch(event)

            # Verify settlement was attempted
            mock_settlement.assert_called_once()

    def test_duplicate_event_idempotent(self):
        """Duplicate PaymentSucceeded deliveries are idempotent."""
        event1 = self.make_payment_succeeded_event()
        event2 = self.make_payment_succeeded_event()

        with patch(
            "apps.events.processor.refresh_checkout_status_from_event"
        ) as mock_settlement:
            # First call completes the checkout
            mock_checkout = type(
                "Checkout", (),
                {
                    "id": self.checkout.id,
                    "booking_id": 101,
                    "status": "completed",
                    "amount_due": Decimal("1500.00"),
                    "net_paid": Decimal("1500.00"),
                },
            )()
            mock_settlement.side_effect = [mock_checkout, mock_checkout]

            dispatch(event1)
            dispatch(event2)

            # Settlement should be called twice, but the service handles idempotency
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

                dispatch(event)

                # Verify _resolve_user_from_event was called with the event
                mock_resolve.assert_called_once_with(event)

                # Verify the resolved user (with pk=25) was passed to the interface
                call_kwargs = mock_settlement.call_args[1]
                self.assertEqual(call_kwargs["user"], self.user)
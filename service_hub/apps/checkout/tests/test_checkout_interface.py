from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from apps.payments.interfaces.payment_interface import PaymentSummaryDTO

from apps.checkout.interfaces.checkout_interface import (
    CheckoutInterfaceError,
    CheckoutSummaryDTO,
    refresh_checkout_status_from_event,
)


class CheckoutInterfaceTests(TestCase):
    """Tests for the Checkout public interface."""

    def test_interface_error_is_exception(self):
        """CheckoutInterfaceError should be a raised exception."""
        self.assertIsInstance(CheckoutInterfaceError(), Exception)

    def test_refresh_checkout_status_from_event_invalid_booking(self):
        """Refreshing status for a non-existent booking should raise InterfaceError."""
        with self.assertRaises(CheckoutInterfaceError):
            refresh_checkout_status_from_event(
                booking_id=99999,
                user=None,  # type: ignore[arg-type]
            )

    def test_dto_fields_present(self):
        """CheckoutSummaryDTO should have the expected fields."""
        dto = CheckoutSummaryDTO(
            checkout_id="test-uuid",
            booking_id=1,
            status="pending",
            amount_due=Decimal("100.00"),
            net_paid=Decimal("0.00"),
            outstanding_balance=Decimal("100.00"),
        )
        self.assertEqual(dto.checkout_id, "test-uuid")
        self.assertEqual(dto.booking_id, 1)
        self.assertEqual(dto.status, "pending")
        self.assertEqual(dto.amount_due, Decimal("100.00"))
        self.assertEqual(dto.net_paid, Decimal("0.00"))
        self.assertEqual(dto.outstanding_balance, Decimal("100.00"))


class RefreshCheckoutStatusFromEventIntegrationTests(TestCase):
    """Integration tests for refresh_checkout_status_from_event."""

    def setUp(self):
        from apps.checkout.models import Checkout

        self.checkout = Checkout.objects.create(
            booking_id=101,
            customer_id=25,
            amount_due=Decimal("1500.00"),
            currency="KES",
            status="pending",
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    def test_successful_refresh(self):
        """Successfully refresh checkout status from event with valid user."""
        from unittest.mock import patch

        with (
            patch(
                "apps.checkout.services.settlement_service.SettlementService.refresh_checkout_status"
            ) as mock_refresh,
            patch(
                "apps.checkout.interfaces.checkout_interface.get_payment_summary_for_checkout"
            ) as mock_summary
        ):

            mock_refresh.return_value = self.checkout

            mock_summary.return_value = PaymentSummaryDTO(
                booking_id=self.checkout.booking_id,
                booking_price=Decimal("1500.00"),
                net_paid=Decimal("500.00"),
                outstanding_balance=Decimal("1000.00")
            )
            dto = refresh_checkout_status_from_event(
                booking_id=self.checkout.booking_id,
                user=self.checkout.customer_id
            )
            self.assertIsInstance(dto, CheckoutSummaryDTO)
            self.assertEqual(dto.checkout_id, str(self.checkout.id))
            self.assertEqual(dto.booking_id, self.checkout.booking_id)
            self.assertEqual(dto.status, self.checkout.status)

            self.assertEqual(dto.amount_due, Decimal("1500.00"))
            self.assertEqual(dto.net_paid, Decimal("500.00"))
            self.assertEqual(dto.outstanding_balance, Decimal("1000.00"))

            mock_refresh.assert_called_once_with(
                checkout_id=self.checkout.id,
                user=self.checkout.customer_id
            )

            mock_summary.assert_called_once_with(
                booking_id=self.checkout.booking_id
            )

    def test_nonexistent_booking_raises_error(self):
        """Refreshing for a non-existent booking should raise CheckoutInterfaceError."""
        with self.assertRaises(CheckoutInterfaceError):
            refresh_checkout_status_from_event(
                booking_id=99999,
                user=25,
            )

    def test_service_failure_wrapped_as_interface_error(self):
        """A service-level exception should be wrapped in CheckoutInterfaceError."""
        from unittest.mock import patch

        with patch(
            "apps.checkout.services.settlement_service.SettlementService.refresh_checkout_status"
        ) as mock_refresh:
            mock_refresh.side_effect = RuntimeError("boom")

            with self.assertRaises(CheckoutInterfaceError):
                refresh_checkout_status_from_event(
                    booking_id=self.checkout.booking_id,
                    user=self.checkout.customer_id,
                )

            mock_refresh.assert_called_once()
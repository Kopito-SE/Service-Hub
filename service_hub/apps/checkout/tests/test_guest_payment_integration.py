"""
Regression tests for guest M-Pesa payment.

The older unit tests mocked ``initiate_mpesa_payment`` and the payment summary,
so they never noticed that the real interface did not accept ``allow_guest``
and that creating a payment with ``recorded_by=None`` crashed. These tests run
the real Checkout -> Payments path and only fake the call to Daraja.
"""
import hashlib
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.bookings.models import Booking
from apps.businesses.models import Business
from apps.checkout.models import Checkout
from apps.checkout.services.checkout_payment_service import (
    CheckoutPaymentService,
)
from apps.payments.models import Payment
from apps.payments.providers.base import ProviderInitiationResult
from apps.payments.providers.mpesa import MpesaRejectedError
from apps.payments.services.payment_service import PaymentService
from apps.service_catalog.models import Service

User = get_user_model()

PROVIDER = "apps.payments.providers.registry.payment_provider_registry.get_provider"


class GuestPaymentIntegrationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="guest-pay-owner")
        self.registered = User.objects.create_user(username="guest-pay-user")

        self.business = Business.objects.create(owner=self.owner, name="Guest Pay Biz")
        self.service = Service.objects.create(
            business=self.business,
            name="Cut",
            price=Decimal("500.00"),
            duration_minutes=60,
        )

        start = timezone.now() + timedelta(days=1)
        self.guest_booking = Booking.objects.create(
            guest_customer_id=77,
            business=self.business,
            service=self.service,
            start_time=start,
            end_time=start + timedelta(hours=1),
            price_at_booking=Decimal("500.00"),
        )
        self.registered_booking = Booking.objects.create(
            customer=self.registered,
            business=self.business,
            service=self.service,
            start_time=start + timedelta(days=1),
            end_time=start + timedelta(days=1, hours=1),
            price_at_booking=Decimal("500.00"),
        )

        self.token = "guest-token-value"
        self.checkout = Checkout.objects.create(
            booking_id=self.guest_booking.pk,
            guest_customer_id=77,
            guest_access_token_hash=hashlib.sha256(self.token.encode()).hexdigest(),
            amount_due=Decimal("500.00"),
            currency="KES",
            status=Checkout.Status.PENDING,
            expires_at=timezone.now() + timedelta(minutes=15),
        )

    def _provider(self):
        provider = Mock()
        provider.initiate.return_value = ProviderInitiationResult(
            provider_code="daraja",
            provider_reference="ws_CO_guest_1",
            merchant_reference="merchant_guest_1",
            result_code="0",
            description="Success",
        )
        return provider

    @patch(PROVIDER)
    def test_guest_can_start_an_stk_push(self, get_provider):
        get_provider.return_value = self._provider()

        result = CheckoutPaymentService.initiate_mpesa_payment(
            checkout_id=self.checkout.pk,
            phone_number="254712345678",
            guest_access_token=self.token,
        )

        self.assertEqual(result.booking_id, self.guest_booking.pk)
        payment = Payment.objects.get(booking=self.guest_booking)
        self.assertIsNone(payment.recorded_by)
        self.assertEqual(payment.amount, Decimal("500.00"))
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.phone_number, "254712345678")

    @patch(PROVIDER)
    def test_wrong_guest_token_creates_no_payment(self, get_provider):
        get_provider.return_value = self._provider()

        with self.assertRaises(ValidationError):
            CheckoutPaymentService.initiate_mpesa_payment(
                checkout_id=self.checkout.pk,
                phone_number="254712345678",
                guest_access_token="not-the-token",
            )

        self.assertFalse(Payment.objects.exists())

    @patch(PROVIDER)
    def test_daraja_rejection_is_a_validation_error_not_a_server_error(self, get_provider):
        provider = self._provider()
        provider.initiate.side_effect = MpesaRejectedError("Invalid PartyA")
        get_provider.return_value = provider

        with self.assertRaises(ValidationError) as ctx:
            CheckoutPaymentService.initiate_mpesa_payment(
                checkout_id=self.checkout.pk,
                phone_number="254712345678",
                guest_access_token=self.token,
            )

        self.assertIn("Invalid PartyA", str(ctx.exception.detail))

    def test_guest_flag_is_refused_for_a_registered_customers_booking(self):
        with self.assertRaises(ValidationError):
            PaymentService.create_payment(
                booking_id=self.registered_booking.pk,
                amount=Decimal("500.00"),
                method=Payment.Method.MPESA,
                recorded_by=None,
                allow_guest=True,
            )

    def test_guest_flag_cannot_be_combined_with_a_user(self):
        with self.assertRaises(ValidationError):
            PaymentService.create_payment(
                booking_id=self.guest_booking.pk,
                amount=Decimal("500.00"),
                method=Payment.Method.MPESA,
                recorded_by=self.owner,
                allow_guest=True,
            )

    def test_missing_user_without_guest_flag_is_a_validation_error(self):
        # Used to raise AttributeError ('NoneType' has no attribute 'pk').
        with self.assertRaises(ValidationError):
            PaymentService.create_payment(
                booking_id=self.guest_booking.pk,
                amount=Decimal("500.00"),
                method=Payment.Method.MPESA,
                recorded_by=None,
            )

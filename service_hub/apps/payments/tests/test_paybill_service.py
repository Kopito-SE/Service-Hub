from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.businesses.models import Business
from apps.bookings.models import Booking

from apps.service_catalog.models import Service
from apps.payments.models import Payment

from apps.payments.services.paybill_service import (
    PayBillPaymentService
)

User = get_user_model()

class PayBillPaymentServiceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="paybill_owner",
            password="test-password-123",
        )

        self.customer = User.objects.create_user(
            username="paybill_customer",
            password="test-password-123"
        )

        self.business = Business.objects.create(
            owner=self.owner,
            name="PayBill Test Business"
        )

        self.service = Service.objects.create(
            business=self.business,
            name="Consultation",
            price=Decimal("1000.00"),
            duration_minutes=60
        )

        start_time = timezone.now() + timedelta(days=7)

        self.booking = Booking.objects.create(
            customer=self.customer,
            business=self.business,
            service=self.service,
            start_time=start_time,
            end_time=start_time + timedelta(hours=1),
            price_at_booking=Decimal("1000.00"),
            status=Booking.Status.PENDING,
        )

    def create_paybill_payment(self, amount="500.00"):
        return PayBillPaymentService.create_payment_attempt(
            booking_id=self.booking.pk,
            amount=Decimal(amount),
            recorded_by=self.owner
        )

    def test_creates_pending_paybill_payment(self):
        payment = self.create_paybill_payment()

        self.assertEqual(
            payment.method,
            Payment.Method.MPESA
        )

        self.assertEqual(
            payment.mpesa_channel,
            payment.MpesaChannel.PAYBILL
        )

        self.assertEqual(
            payment.status,
            payment.Status.PENDING
        )

        self.assertTrue(payment.account_reference)
        self.assertTrue(payment.account_reference.startswith("SH-"))

    def test_account_reference_is_unique(self):
        first = self.create_paybill_payment()

        # Complete the first attempt so a new attempt can be created.
        Payment.objects.filter(pk=first.pk).update(
            status=Payment.Status.FAILED
        )

        second = self.create_paybill_payment()

        self.assertNotEqual(
            first.account_reference,
            second.account_reference,
        )

    def test_reuse_existing_pending_paybill_attempt(self):
        first = self.create_paybill_payment()

        second = self.create_paybill_payment()
        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            Payment.objects.filter(
                booking=self.booking,
                mpesa_channel=Payment.MpesaChannel.PAYBILL
            ).count(),
            1,
        )

    def test_rejects_different_amount_for_existing_attempt(self):
        self.create_paybill_payment(
            amount="500.00"
        )
        with self.assertRaises(ValidationError):
            self.create_paybill_payment(amount="700.00")

    def test_rejects_fractional_kes_amount(self):
        with self.assertRaises(ValidationError):
            self.create_paybill_payment(amount="500.50")

    def test_rejects_when_stk_push_is_pending(self):
        Payment.objects.create(
            booking=self.booking,
            amount=Decimal("500.00"),
            method=Payment.Method.MPESA,
            mpesa_channel=Payment.MpesaChannel.STK_PUSH,
            phone_number="254712345678",
            status=Payment.Status.PENDING
        )

        with self.assertRaises(ValidationError):
            self.create_paybill_payment()

    def test_paybill_payment_cannot_exceed_outstanding_balance(self):
        with self.assertRaises(ValidationError):
            self.create_paybill_payment(amount="1500.00")

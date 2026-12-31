import hashlib
from datetime import timedelta

from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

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
from django.urls import reverse

from rest_framework.test import APIClient

User = get_user_model()

PROVIDER = "apps.payments.providers.registry.payment_provider_registry.get_provider"


class GuestPaymentIntegrationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="guest-pay-owner")
        self.registered = User.objects.create_user(username="guest-pay-user")

        self.client = APIClient()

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
    def test_guest_can_initiate_paybill_and_retrieve_payment_status(self):
        # 1. Guest initiates PayBill through the actual API.
        paybill_url = reverse(
            "checkout-paybill-payment",
            kwargs={"checkout_id": self.checkout.pk}
        )

        response = self.client.post(
            paybill_url,
            {},
            format="json",
            HTTP_X_GUEST_CHECKOUT_TOKEN=self.token,
        )

        self.assertEqual(
            response.status_code,
            202,
            response.data
        )
        payment_data = response.data["payment"]

        self.assertEqual(payment_data["status"], "pending")
        self.assertEqual(payment_data["method"], "mpesa")

        self.assertEqual(payment_data["mpesa_channel"], "paybill")

        self.assertTrue(payment_data["paybill_number"])
        self.assertTrue(payment_data["account_reference"])

        # 2. Verify that real Payment record was created
        payment = Payment.objects.get(
            pk=payment_data["id"]
        )

        self.assertEqual(payment.booking_id, self.guest_booking.pk)
        self.assertIsNone(payment.recorded_by)

        self.assertEqual(payment.amount, Decimal("500.00"))
        self.assertEqual(payment.status, Payment.Status.PENDING)

        self.assertEqual(payment.mpesa_channel, "paybill")
        self.assertEqual(
            payment.account_reference,
            payment_data["account_reference"]
        )

        # 3. Guest retries payment status through the actual API
        status_url = reverse(
            "checkout-payment-status",
            kwargs={
                "checkout_id": self.checkout.pk,
                "payment_id": payment.pk,
            }
        )
        status_response = self.client.get(
            status_url,
            HTTP_X_GUEST_CHECKOUT_TOKEN=self.token
        )

        self.assertEqual(
            status_response.status_code,
            200,
            status_response.data
        )

        self.assertEqual(
            status_response.data["payment_id"],
            payment.pk
        )

        self.assertEqual(
            status_response.data["booking_id"],
            self.guest_booking.pk
        )

        self.assertEqual(
            status_response.data["status"],
            "pending"
        )

    def test_invalid_guest_token_cannot_initiate_paybill_through_api(self):
        paybill_url = reverse(
            "checkout-paybill-payment",
            kwargs={"checkout_id": self.checkout.pk}
        )

        response = self.client.post(
            paybill_url,
            {},
            format="json",
            HTTP_X_GUEST_CHECKOUT_TOKEN="invalid-token"
        )

        self.assertEqual(
            response.status_code,
            400,
            response.data
        )

        self.assertFalse(
            Payment.objects.filter(
                booking=self.guest_booking
            ).exists()
        )

    @override_settings(MPESA_CALLBACK_TOKEN="test-callback-token")
    def test_guest_paybill_payment_completes_through_real_c2b_callbacks(self):
        # 1. Guest initiates PayBill through the actual Checkout API.
        paybill_url = reverse(
            "checkout-paybill-payment",
            kwargs={"checkout_id": self.checkout.pk},
        )

        initiation_response = self.client.post(
            paybill_url,
            {},
            format="json",
            HTTP_X_GUEST_CHECKOUT_TOKEN=self.token
        )

        self.assertEqual(
            initiation_response.status_code,
            202,
            initiation_response.data
        )

        payment_data = initiation_response.data["payment"]
        payment = Payment.objects.get(pk=payment_data["id"])

        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertIsNone(payment.recorded_by)

        self.assertEqual(payment.mpesa_channel, "paybill")

        # 2. Construct a genuine C2B callback payload using the actual values
        # generated during payment initiation

        callback_payload = {
            "TransactionType": "Pay Bill",
            "TransID": "QHX1234567",
            "TransTime": "20261227114500",
            "TransAmount": str(payment.amount),
            "BusinessShortCode": payment_data["paybill_number"],
            "BillRefNumber": payment.account_reference,
            "MSISDN": "254712345678"
        }

        callback_token = "test-callback-token"
        validation_url = (
            reverse("mpesa-paybill-validation")
            + f"?token={callback_token}"
        )

        confirmation_url = (
            reverse("mpesa-paybill-confirmation")
            + f"?token={callback_token}"
        )

        # 3. Safaricom's C2B validation callback. This exercises the real validate_callback() method
        validation_response = self.client.post(
            validation_url,
            callback_payload,
            format="json"
        )

        self.assertEqual(
            validation_response.status_code,
            200,
            validation_response.data
        )

        self.assertEqual(
            validation_response.data["ResultCode"],
            0,
            validation_response.data
        )

        # Payment must still be pending after validation
        payment.refresh_from_db()

        self.assertEqual(
            payment.status,
            Payment.Status.PENDING
        )

        # 4. Safaricom's C2B confirmation callback.
        # This exercises the real process_confirmation() method
        confirmation_response = self.client.post(
            confirmation_url,
            callback_payload,
            format="json"
        )

        self.assertEqual(
            confirmation_response.status_code,
            200,
            confirmation_response.data
        )

        self.assertEqual(
            confirmation_response.data["ResultCode"],
            0,
            confirmation_response.data
        )

        # 4b. Safaricom retries the same confirmation callback.
        duplicate_response = self.client.post(
            confirmation_url,
            callback_payload,
            format="json"
        )

        self.assertEqual(
            duplicate_response.status_code,
            200,
            duplicate_response.data
        )

        self.assertEqual(
            duplicate_response.data["ResultCode"],
            0,
            duplicate_response.data
        )

        # 5. Verify the actual database record was updated
        payment.refresh_from_db()

        self.assertEqual(
            payment.status,
            Payment.Status.SUCCEEDED
        )

        self.assertEqual(
            payment.mpesa_receipt_number,
            "QHX1234567"
        )

        self.assertEqual(
            payment.transaction_reference,
            "QHX1234567"
        )

        self.assertEqual(
            payment.phone_number,
            "254712345678"
        )

        self.assertIsNotNone(payment.callback_received_at)

        # 6. Guest retries the updated payment status through Checkout API.
        status_url = reverse(
            "checkout-payment-status",
            kwargs={
                "checkout_id": self.checkout.pk,
                "payment_id": payment.pk
            },
        )

        status_response = self.client.get(
            status_url,
            HTTP_X_GUEST_CHECKOUT_TOKEN=self.token
        )

        self.assertEqual(
            status_response.status_code,
            200,
            status_response.data
        )

        self.assertEqual(
            status_response.data["payment_id"],
            payment.pk
        )

        self.assertEqual(
            status_response.data["booking_id"],
            self.guest_booking.pk
        )

        self.assertEqual(
            status_response.data["status"],
            "succeeded",
        )
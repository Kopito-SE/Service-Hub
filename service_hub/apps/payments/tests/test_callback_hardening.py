from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Booking
from apps.businesses.models import Business
from apps.payments.models import Payment
from apps.payments.services.mpesa_service import MpesaPaymentService
from apps.service_catalog.models import Service

User = get_user_model()


def success_callback(checkout_id="ws_CO_late_1", merchant_id="merchant_late_1"):
    return {
        "Body": {
            "stkCallback": {
                "MerchantRequestID": merchant_id,
                "CheckoutRequestID": checkout_id,
                "ResultCode": 0,
                "ResultDesc": "The service request is processed successfully.",
                "CallbackMetadata": {
                    "Item": [
                        {"Name": "Amount", "Value": 100},
                        {"Name": "MpesaReceiptNumber", "Value": "QLATE123"},
                        {"Name": "PhoneNumber", "Value": 254712345678},
                    ]
                },
            }
        }
    }


class LateCallbackTests(TestCase):
    def setUp(self):
        owner = User.objects.create_user(username="late-owner")
        business = Business.objects.create(owner=owner, name="Late Biz")
        service = Service.objects.create(
            business=business, name="Svc", price=Decimal("500.00"), duration_minutes=60
        )
        start = timezone.now() + timedelta(days=1)
        booking = Booking.objects.create(
            customer=owner, business=business, service=service,
            start_time=start, end_time=start + timedelta(hours=1),
            price_at_booking=Decimal("500.00"),
        )
        self.payment = Payment.objects.create(
            booking=booking, amount=Decimal("100.00"), currency="KES",
            method=Payment.Method.MPESA, status=Payment.Status.FAILED,
            recorded_by=owner, phone_number="254712345678",
            checkout_request_id="ws_CO_late_1", merchant_request_id="merchant_late_1",
        )

    def test_success_after_failure_is_flagged_not_reopened(self):
        processed = MpesaPaymentService.process_callback(success_callback())

        self.assertFalse(processed)
        self.payment.refresh_from_db()
        # Never flipped to succeeded automatically...
        self.assertEqual(self.payment.status, Payment.Status.FAILED)
        # ...but a human is told, with the receipt to reconcile against.
        self.assertIn("QLATE123", self.payment.provider_result_description)
        self.assertIn("manual reconciliation", self.payment.provider_result_description.lower())
        self.assertIsNotNone(self.payment.callback_received_at)


@override_settings(ALLOWED_HOSTS=["testserver"], MPESA_CALLBACK_TOKEN="s3cret-token")
class CallbackTokenTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = reverse("payment-callback")

    def test_callback_without_token_is_rejected(self):
        response = self.client.post(self.url, success_callback(), format="json")
        self.assertEqual(response.status_code, 403)

    def test_callback_with_wrong_token_is_rejected(self):
        response = self.client.post(self.url + "?token=nope", success_callback(), format="json")
        self.assertEqual(response.status_code, 403)

    def test_callback_with_correct_token_is_accepted(self):
        response = self.client.post(
            self.url + "?token=s3cret-token", success_callback(), format="json"
        )
        self.assertEqual(response.status_code, 200)


@override_settings(ALLOWED_HOSTS=["testserver"], MPESA_CALLBACK_TOKEN="")
class CallbackTokenConfigurationTests(TestCase):
    def test_callback_is_rejected_when_token_is_not_configured(self):
        response = APIClient().post(
            reverse("payment-callback"), success_callback(), format="json"
        )
        self.assertEqual(response.status_code, 403)
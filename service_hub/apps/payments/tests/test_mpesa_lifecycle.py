
from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.businesses.models import Business
from apps.service_catalog.models import Service
from apps.bookings.models import Booking
from apps.payments.models import Payment
from apps.payments.services.mpesa_service import MpesaPaymentService
from apps.payments.providers.base import ProviderInitiationResult
from apps.payments.providers.mpesa import MpesaOutcomeUnknownError


class MpesaPaymentLifecycleTests(TestCase):
    def setUp(self):
        User = get_user_model()

        self.owner = User.objects.create_user(
            username="lifecycle-owner",
            password="test-password",
        )

        self.business = Business.objects.create(
            owner=self.owner,
            name="LifeCycle Test Business",
        )

        self.service = Service.objects.create(
            business=self.business,
            name="Consultation",
            price=Decimal("500.00"),
            duration_minutes=60,
        )

        start = timezone.now() + timedelta(days=1)

        self.booking = Booking.objects.create(
            customer=self.owner,
            business=self.business,
            service=self.service,
            start_time=start,
            end_time=start + timedelta(minutes=60),
            price_at_booking=Decimal("500.00"),
        )

    def create_mock_provider(self, checkout_id, merchant_id):
        """Create a mock provider with a successful STK response."""
        mock_provider = Mock()

        mock_provider.initiate.return_value = ProviderInitiationResult(
            provider_code="daraja",
            provider_reference=checkout_id,
            merchant_reference=merchant_id,
            result_code="0",
            description="Success. Request accepted for processing",
        )

        return mock_provider

    @patch(
        "apps.payments.providers.registry.payment_provider_registry.get_provider"
    )
    def test_complete_stk_payment_lifecycle(self, mock_get_provider):
        mock_provider = self.create_mock_provider(
            checkout_id="checkout_lifecycle_123",
            merchant_id="merchant_lifecycle_123",
        )
        mock_get_provider.return_value = mock_provider

        # 1. Initiate payment.
        payment = MpesaPaymentService.initiate_payment(
            booking_id=self.booking.pk,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=self.owner,
        )

        # 2. Verify initial payment.
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.amount, Decimal("100.00"))
        self.assertEqual(payment.phone_number, "254712345678")

        self.assertEqual(
            payment.checkout_request_id,
            "checkout_lifecycle_123",
        )
        self.assertEqual(
            payment.merchant_request_id,
            "merchant_lifecycle_123",
        )

        mock_get_provider.assert_called_once_with("daraja")
        mock_provider.initiate.assert_called_once()

        # 3. Simulate the customer authorizing the STK request.
        callback_data = {
            "Body": {
                "stkCallback": {
                    "MerchantRequestID": "merchant_lifecycle_123",
                    "CheckoutRequestID": "checkout_lifecycle_123",
                    "ResultCode": 0,
                    "ResultDesc": (
                        "The service request is processed successfully."
                    ),
                    "CallbackMetadata": {
                        "Item": [
                            {"Name": "Amount", "Value": 100},
                            {
                                "Name": "MpesaReceiptNumber",
                                "Value": "LIFECYCLE123",
                            },
                            {
                                "Name": "PhoneNumber",
                                "Value": 254712345678,
                            },
                        ]
                    },
                }
            }
        }

        # 4. Process callback.
        with patch(
            "apps.payments.services.mpesa_service.EventsInterface.publish"
        ) as mock_record_event:
            result = MpesaPaymentService.process_callback(callback_data)

            self.assertTrue(result)
            mock_record_event.assert_called_once()

            event = mock_record_event.call_args.args[0]
            self.assertEqual(event.payment_id, payment.pk)

        # 5. Verify payment was updated.
        payment.refresh_from_db()

        self.assertEqual(payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(
            payment.mpesa_receipt_number,
            "LIFECYCLE123",
        )
        self.assertIsNotNone(payment.callback_received_at)

    @patch(
        "apps.payments.providers.registry.payment_provider_registry.get_provider"
    )
    def test_cancelled_stk_payment_lifecycle(self, mock_get_provider):
        mock_provider = self.create_mock_provider(
            checkout_id="checkout_cancel_123",
            merchant_id="merchant_cancel_123",
        )
        mock_get_provider.return_value = mock_provider

        # 1. Initiate payment.
        payment = MpesaPaymentService.initiate_payment(
            booking_id=self.booking.pk,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=self.owner,
        )

        self.assertEqual(payment.status, Payment.Status.PENDING)
        mock_provider.initiate.assert_called_once()

        # 2. Simulate the customer cancelling the STK prompt.
        callback_data = {
            "Body": {
                "stkCallback": {
                    "MerchantRequestID": "merchant_cancel_123",
                    "CheckoutRequestID": "checkout_cancel_123",
                    "ResultCode": 1032,
                    "ResultDesc": "Request cancelled by user.",
                }
            }
        }

        # 3. Process failure callback.
        with patch(
            "apps.payments.services.mpesa_service.EventsInterface.publish"
        ) as mock_record_event:
            result = MpesaPaymentService.process_callback(callback_data)

            self.assertTrue(result)
            mock_record_event.assert_called_once()

            event = mock_record_event.call_args.args[0]
            self.assertEqual(event.payment_id, payment.pk)

        # 4. Verify payment was marked failed.
        payment.refresh_from_db()

        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertEqual(payment.mpesa_receipt_number, "")
        self.assertIsNotNone(payment.callback_received_at)
        self.assertEqual(payment.provider_result_code, "1032")

    @patch(
        "apps.payments.providers.registry.payment_provider_registry.get_provider"
    )
    def test_stk_initiation_error_keeps_payment_pending(
        self, mock_get_provider
    ):
        mock_provider = Mock()

        # Simulate an ambiguous Daraja timeout.
        mock_provider.initiate.side_effect = MpesaOutcomeUnknownError(
            "The STK outcome is unknown. Check its status before retrying"
        )

        mock_get_provider.return_value = mock_provider

        # 1. Initiation should raise the provider error.
        with self.assertRaises(MpesaOutcomeUnknownError):
            MpesaPaymentService.initiate_payment(
                booking_id=self.booking.pk,
                amount=Decimal("100.00"),
                phone_number="254712345678",
                recorded_by=self.owner,
            )

        # 2. Retrieve the payment created before the provider request.
        payment = Payment.objects.get(booking=self.booking)

        # 3. The payment must remain pending for reconciliation.
        self.assertEqual(payment.status, Payment.Status.PENDING)

        # 4. The provider error should be saved.
        self.assertIn(
            "outcome is unknown",
            payment.provider_result_description.lower(),
        )

        # 5. Only one provider request should have been attempted.
        mock_provider.initiate.assert_called_once()

        # 6. No provider checkout ID was received.
        self.assertIn(payment.checkout_request_id, (None, ""))

    @patch(
        "apps.payments.providers.registry.payment_provider_registry.get_provider"
    )
    @patch("apps.payments.services.mpesa_service.timezone.now")
    def test_stale_pending_without_checkout_id_allows_fresh_stk_attempt(
        self, mock_now, mock_get_provider
    ):
        first_provider = self.create_mock_provider(
            checkout_id="checkout_stale_123",
            merchant_id="merchant_stale_123",
        )
        second_provider = self.create_mock_provider(
            checkout_id="checkout_fresh_123",
            merchant_id="merchant_fresh_123",
        )
        mock_get_provider.side_effect = [first_provider, second_provider]

        first_now = timezone.now()
        mock_now.return_value = first_now

        first = MpesaPaymentService.initiate_payment(
            booking_id=self.booking.pk,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=self.owner,
        )

        # Simulate an older locally-created pending attempt that never received
        # a CheckoutRequestID (e.g. request outcome was unknown).
        first.checkout_request_id = None
        first.updated_at = first.created_at
        first.save(update_fields=["checkout_request_id", "updated_at"])

        mock_now.return_value = first_now + timedelta(minutes=11)

        second = MpesaPaymentService.initiate_payment(
            booking_id=self.booking.pk,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=self.owner,
        )

        self.assertNotEqual(second.pk, first.pk)
        first.refresh_from_db()
        self.assertEqual(first.status, Payment.Status.PENDING)
        self.assertEqual(second.status, Payment.Status.PENDING)
        self.assertEqual(second.checkout_request_id, "checkout_fresh_123")
        first_provider.initiate.assert_called_once()
        second_provider.initiate.assert_called_once()

    @patch(
        "apps.payments.providers.mpesa.MpesaClient.query_stk_push"
    )
    @patch(
        "apps.payments.providers.registry.payment_provider_registry.get_provider"
    )
    def test_retry_reuses_existing_pending_attempt(
        self, mock_get_provider, mock_query
    ):
        mock_provider = self.create_mock_provider(
            checkout_id="checkout_pending_123",
            merchant_id="merchant_pending_123",
        )
        mock_get_provider.return_value = mock_provider

        payment = MpesaPaymentService.initiate_payment(
            booking_id=self.booking.pk,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=self.owner,
        )

        mock_query.return_value = {
            "ResponseCode": "0",
            "ResultCode": None,
            "ResultDesc": "Still processing",
            "CheckoutRequestID": payment.checkout_request_id,
        }

        retry = MpesaPaymentService.initiate_payment(
            booking_id=self.booking.pk,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=self.owner,
        )

        self.assertEqual(retry.pk, payment.pk)
        self.assertEqual(
            Payment.objects.filter(
                booking=self.booking, method=Payment.Method.MPESA
            ).count(),
            1,
        )
        mock_provider.initiate.assert_called_once()
        mock_query.assert_called_once_with(
            checkout_request_id="checkout_pending_123"
        )

    @patch(
        "apps.payments.providers.mpesa.MpesaClient.query_stk_push"
    )
    @patch(
        "apps.payments.providers.registry.payment_provider_registry.get_provider"
    )
    def test_retry_creates_new_attempt_after_terminal_query_failure(
        self, mock_get_provider, mock_query
    ):
        first_provider = self.create_mock_provider(
            checkout_id="checkout_first_123",
            merchant_id="merchant_first_123",
        )
        second_provider = self.create_mock_provider(
            checkout_id="checkout_second_123",
            merchant_id="merchant_second_123",
        )
        mock_get_provider.side_effect = [first_provider, second_provider]

        first = MpesaPaymentService.initiate_payment(
            booking_id=self.booking.pk,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=self.owner,
        )

        mock_query.return_value = {
            "ResponseCode": "0",
            "ResultCode": "1032",
            "ResultDesc": "Request cancelled by user.",
            "CheckoutRequestID": first.checkout_request_id,
        }

        second = MpesaPaymentService.initiate_payment(
            booking_id=self.booking.pk,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=self.owner,
        )

        self.assertNotEqual(second.pk, first.pk)
        first.refresh_from_db()
        self.assertEqual(first.status, Payment.Status.FAILED)
        self.assertEqual(second.status, Payment.Status.PENDING)
        self.assertEqual(second.checkout_request_id, "checkout_second_123")
        first_provider.initiate.assert_called_once()
        second_provider.initiate.assert_called_once()
        mock_query.assert_called_once_with(
            checkout_request_id="checkout_first_123"
        )

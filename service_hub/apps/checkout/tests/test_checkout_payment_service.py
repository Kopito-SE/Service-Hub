from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch, Mock

from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.checkout.services.checkout_payment_service import (
    CheckoutPaymentService,
)

class CheckoutPaymentServiceTests(SimpleTestCase):
    def setUp(self):

        self.checkout = Mock()
        self.checkout.pk = 12
        self.checkout.booking_id = 40
        self.checkout.customer_id = None
        self.checkout.guest_customer_id = 77
        self.checkout.amount_due = Decimal("100.00")
        self.checkout.status = "pending"
        self.checkout.expires_at = timezone.now() + timedelta(minutes=10)

        self.summary = Mock()
        self.summary.booking_price = Decimal("100.00")
        self.summary.net_paid = Decimal("0.00")
        self.summary.outstanding_balance = Decimal("100.00")

    @patch("apps.checkout.services.checkout_payment_service.initiate_mpesa_payment")
    @patch("apps.checkout.services.checkout_payment_service.get_payment_summary_for_checkout")
    @patch("apps.checkout.services.checkout_payment_service.CheckoutService.verify_guest_access")

    def test_guest_checkout_initiate_stk_push(
            self,
            verify_guest,
            get_summary,
            initiate_payment
    ):
        verify_guest.return_value = self.checkout
        get_summary.return_value = self.summary
        initiate_payment.return_value = Mock(id=9)

        result = CheckoutPaymentService.initiate_mpesa_payment(
            checkout_id=12,
            phone_number="254712345678",
            guest_access_token="valid-token"
        )

        initiate_payment.assert_called_once_with(
            booking_id=40,
            amount=Decimal("100.00"),
            phone_number="254712345678",
            recorded_by=None,
            allow_guest=True
        )

        self.assertEqual(result.checkout_id, 12)
        self.assertEqual(result.booking_id, 40)

    @patch("apps.checkout.services.checkout_payment_service.create_paybill_payment")
    @patch("apps.checkout.services.checkout_payment_service.get_payment_summary_for_checkout")
    @patch("apps.checkout.services.checkout_payment_service.CheckoutService.verify_guest_access")
    def test_guest_checkout_initiate_paybill(
            self,
            verify_guest,
            get_summary,
            initiate_payment
    ):
        verify_guest.return_value = self.checkout
        get_summary.return_value = self.summary
        initiate_payment.return_value = Mock(id=10)

        result = CheckoutPaymentService.initiate_paybill_payment(
            checkout_id=12,
            guest_access_token="valid-token"
        )

        initiate_payment.assert_called_once_with(
            booking_id=40,
            amount=Decimal("100.00"),
            recorded_by=None,
            allow_guest=True
        )

        self.assertEqual(result.checkout_id, 12)
        self.assertEqual(result.booking_id, 40)

    @patch("apps.checkout.services.checkout_payment_service.CheckoutService.verify_guest_access")
    def test_invalid_guest_token_is_rejected(self, verify_guest):
        verify_guest.side_effect = ValidationError(
            "Invalid checkout credentials"
        )

        with self.assertRaises(ValidationError):
            CheckoutPaymentService.initiate_mpesa_payment(
                checkout_id=12,
                phone_number="254712345678",
                guest_access_token="invalid-token"
            )

    @patch("apps.checkout.services.checkout_payment_service.create_paybill_payment")
    @patch("apps.checkout.services.checkout_payment_service.CheckoutService.verify_guest_access")
    def test_invalid_guest_token_rejects_paybill(
            self,
            verify_guest,
            initiate_payment
    ):
        verify_guest.side_effect = ValidationError(
            "Invalid checkout credentials"
        )

        with self.assertRaises(ValidationError):
            CheckoutPaymentService.initiate_paybill_payment(
                checkout_id=12,
                guest_access_token="Invalid-token"
            )
        initiate_payment.assert_not_called()

    @patch("apps.checkout.services.checkout_payment_service.create_paybill_payment")
    @patch("apps.checkout.services.checkout_payment_service.get_payment_summary_for_checkout")
    @patch("apps.checkout.services.checkout_payment_service.Checkout.objects.get")
    def test_authenticated_customer_initiate_paybill(
            self,
            checkout_get,
            get_summary,
            initiate_payment
    ):
        user = Mock()
        user.is_authenticated = True
        user.pk = 9

        self.checkout.customer_id = 9
        self.checkout.guest_customer_id = None

        checkout_get.return_value = self.checkout
        get_summary.return_value = self.summary
        initiate_payment.return_value = Mock(id=11)

        result = CheckoutPaymentService.initiate_paybill_payment(
            checkout_id=12,
            user=user
        )

        checkout_get.assert_called_once_with(
            pk=12,
            customer_id=9,
            guest_customer_id__isnull=True
        )

        initiate_payment.assert_called_once_with(
            booking_id=40,
            amount=Decimal("100.00"),
            recorded_by=user,
            allow_guest=False
        )

        self.assertEqual(result.checkout_id, 12)

    @patch("apps.checkout.services.checkout_payment_service.create_paybill_payment")
    @patch("apps.checkout.services.checkout_payment_service.get_payment_summary_for_checkout")
    @patch("apps.checkout.services.checkout_payment_service.CheckoutService.verify_guest_access")
    def test_fully_paid_checkout_rejects_paybill(
            self,
            verify_guest,
            get_summary,
            initiate_payment
    ):
        verify_guest.return_value = self.checkout

        self.summary.outstanding_balance = Decimal("0.00")
        get_summary.return_value = self.summary

        with self.assertRaises(ValidationError):
            CheckoutPaymentService.initiate_paybill_payment(
                checkout_id=12,
                guest_access_token="valid-token"
            )

        initiate_payment.assert_not_called()

    @patch("apps.checkout.services.checkout_payment_service.Checkout.objects.get")
    def test_authenticated_checkout_requires_owner(self, checkout_get):
        from django.contrib.auth.models import AnonymousUser

        with self.assertRaises(ValidationError):
            CheckoutPaymentService.initiate_mpesa_payment(
                checkout_id=12,
                phone_number="254712345678",
                user=AnonymousUser()
            )
        checkout_get.assert_not_called()

    @patch("apps.checkout.services.checkout_payment_service.initiate_mpesa_payment")
    @patch("apps.checkout.services.checkout_payment_service.get_payment_summary_for_checkout")
    @patch("apps.checkout.services.checkout_payment_service.CheckoutService.verify_guest_access")
    def test_expired_checkout_rejects_payment(
            self,
            verify_guest,
            get_summary,
            initiate_payment
    ):
        self.checkout.expires_at = timezone.now() - timedelta(seconds=1)
        verify_guest.return_value = self.checkout

        with self.assertRaises(ValidationError):
            CheckoutPaymentService.initiate_mpesa_payment(
                checkout_id=12,
                phone_number="254712345678",
                guest_access_token="valid-token"
            )
        get_summary.assert_not_called()
        initiate_payment.assert_not_called()

    @patch("apps.checkout.services.checkout_payment_service.initiate_mpesa_payment")
    @patch("apps.checkout.services.checkout_payment_service.get_payment_summary_for_checkout")
    @patch("apps.checkout.services.checkout_payment_service.CheckoutService.verify_guest_access")
    def test_fully_paid_checkout_rejects_another_payment(
            self,
            verify_guest,
            get_summary,
            initiate_payment
    ):
        verify_guest.return_value = self.checkout
        self.summary.outstanding_balance=Decimal("0.00")
        get_summary.return_value = self.summary

        with self.assertRaises(ValidationError):
            CheckoutPaymentService.initiate_mpesa_payment(
                checkout_id=12,
                phone_number="254712345678",
                guest_access_token="valid-token"
            )
        initiate_payment.assert_not_called()

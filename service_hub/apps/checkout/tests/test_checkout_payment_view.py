from uuid import uuid4
from decimal import Decimal
from unittest.mock import Mock, patch
from django.contrib.auth import get_user_model

from django.test import TestCase
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

User = get_user_model()

class CheckoutPaymentViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.checkout_id = uuid4()
        self.url = (
            f"/api/v1/checkout/{self.checkout_id}/pay/"
        )

        self.payment = Mock()
        self.payment.id = 25
        self.payment.amount = Decimal("150.00")
        self.payment.status = "pending"
        self.payment.method = "mpesa"

        self.result = Mock()
        self.result.checkout_id = self.checkout_id
        self.result.booking_id = 40
        self.result.payment = self.payment

    @patch("apps.checkout.views.checkout_payment_view.CheckoutPaymentService.initiate_mpesa_payment")
    def test_guest_can_initiate_payment_with_valid_token(
            self,
            initiate_payment
    ):
        initiate_payment.return_value = self.result
        response = self.client.post(
            self.url,
            {"phone_number": "0712345678"},
            format="json",
            HTTP_X_GUEST_CHECKOUT_TOKEN="valid-guest-token"
        )

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        initiate_payment.assert_called_once()

        kwargs = initiate_payment.call_args.kwargs

        self.assertEqual(kwargs["checkout_id"], self.checkout_id)
        self.assertEqual(kwargs["phone_number"], "254712345678")
        self.assertIsNone(kwargs["user"])
        self.assertEqual(
            kwargs["guest_access_token"],
            "valid-guest-token"
        )
    @patch("apps.checkout.views.checkout_payment_view.CheckoutPaymentService.initiate_mpesa_payment")
    def test_authenticated_customer_can_initiate_payment(
            self,
            initiate_payment,
    ):
        initiate_payment.return_value = self.result

        user = User.objects.create_user(
            username="checkoutcustomer",
            password="test-password-123",
        )

        self.client.force_authenticate(user=user)

        response = self.client.post(
            self.url,
            {"phone_number": "0712345678"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_202_ACCEPTED,
        )

        kwargs = initiate_payment.call_args.kwargs

        self.assertEqual(kwargs["user"], user)
        self.assertIsNone(kwargs["guest_access_token"])

    @patch("apps.checkout.views.checkout_payment_view.CheckoutPaymentService.initiate_mpesa_payment")
    def test_missing_guest_token_is_rejected(
            self,
            initiate_payment
    ):
        initiate_payment.side_effect = ValidationError(
            "Authenticated or guest checkout access is required."
        )

        response = self.client.post(
            self.url,
            {"phone_number": "0712345678"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    @patch("apps.checkout.views.checkout_payment_view.CheckoutPaymentService.initiate_mpesa_payment")
    def test_invalid_guest_token_is_rejected(
            self,
            initiate_payment
    ):
        initiate_payment.side_effect = ValidationError(
            "Invalid checkout credentials."
        )

        response = self.client.post(
            self.url,
            {"phone_number": "0712345678"},
            format="json",
            HTTP_X_GUEST_CHECKOUT_TOKEN="invalid-token",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    @patch(
        "apps.checkout.views.checkout_payment_view."
        "CheckoutPaymentService.initiate_mpesa_payment"
    )
    def test_invalid_phone_number_is_rejected(
            self,
            initiate_payment,
    ):
        response = self.client.post(
            self.url,
            {"phone_number": "123"},
            format="json",
            HTTP_X_GUEST_CHECKOUT_TOKEN="valid-token",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        initiate_payment.assert_not_called()

    @patch(
        "apps.checkout.views.checkout_payment_view."
        "CheckoutPaymentService.initiate_mpesa_payment"
    )
    def test_response_contains_payment_details(
            self,
            initiate_payment,
    ):
        initiate_payment.return_value = self.result

        response = self.client.post(
            self.url,
            {"phone_number": "0712345678"},
            format="json",
            HTTP_X_GUEST_CHECKOUT_TOKEN="valid-token",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_202_ACCEPTED,
        )

        self.assertEqual(response.data["checkout_id"], str(self.checkout_id))
        self.assertEqual(response.data["booking_id"], 40)
        self.assertEqual(response.data["payment"]["id"], 25)
        self.assertEqual(response.data["payment"]["amount"], "150.00")
        self.assertEqual(response.data["payment"]["status"], "pending")
        self.assertEqual(response.data["payment"]["method"], "mpesa")


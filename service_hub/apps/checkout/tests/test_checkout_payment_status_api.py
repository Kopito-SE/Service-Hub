from types import SimpleNamespace
from unittest.mock import patch

from uuid import uuid4
from django.test import TestCase

from django.urls import reverse
from rest_framework import status

from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.checkout.services.checkout_payment_service import (
    CheckoutPaymentService
)

class CheckoutPaymentStatusAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.checkout_id = uuid4()
        self.payment_id = 82

        self.url = reverse(
            "checkout-payment-status",
            kwargs={
                "checkout_id": self.checkout_id,
                "payment_id": self.payment_id
            }
        )

        self.payment = SimpleNamespace(
            id=82,
            booking_id=85,
            amount="6.00",
            status="succeeded",
            method="mpesa"
        )

    @patch.object(CheckoutPaymentService,"get_payment_status")
    def test_guest_can_retrieve_payment_status(self, mock_get_status):
        mock_get_status.return_value = self.payment

        response = self.client.get(
            self.url,
            HTTP_X_GUEST_CHECKOUT_TOKEN="valid-guest-token"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(response.data["payment_id"], 82)
        self.assertEqual(response.data["booking_id"], 85)

        self.assertEqual(response.data["amount"], "6.00")
        self.assertEqual(response.data["status"], "succeeded")

        self.assertEqual(response.data["method"], "mpesa")

        mock_get_status.assert_called_once_with(
            checkout_id=self.checkout_id,
            payment_id=self.payment_id,
            user=None,
            guest_access_token="valid-guest-token"
        )

    @patch.object(CheckoutPaymentService, "get_payment_status")
    def test_invalid_guest_token_returns_400(self, mock_get_status):
        mock_get_status.side_effect = ValidationError(
            "Invalid guest checkout token."
        )

        response = self.client.get(
            self.url,
            HTTP_X_GUEST_CHECKOUT_TOKEN="invalid-token"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

    @patch.object(CheckoutPaymentService, "get_payment_status")
    def test_authenticated_customer_can_retrieve_payment_status(
            self,
            mock_get_status
    ):
        mock_get_status.return_value = self.payment

        user = SimpleNamespace(
            pk=16,
            is_authenticated=True
        )

        self.client.force_authenticate(user=user)
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        mock_get_status.assert_called_once_with(
            checkout_id=self.checkout_id,
            payment_id=self.payment_id,
            user=user,
            guest_access_token=None
        )

    @patch.object(CheckoutPaymentService,"get_payment_status")
    def test_payment_not_found_returns_400(self, mock_get_status):
        mock_get_status.side_effect = ValidationError(
            "Payment could not be found for this checkout."
        )

        response = self.client.get(
            self.url,
            HTTP_X_GUEST_CHECKOUT_TOKEN="valid-guest-token"
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_guest_token_and_authentication_returns_400(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )
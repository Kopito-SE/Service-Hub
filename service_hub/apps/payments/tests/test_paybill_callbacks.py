from unittest.mock import patch
from django.test import TestCase, override_settings

from django.urls import reverse
from rest_framework.test import APIClient

@override_settings(MPESA_CALLBACK_TOKEN="test-callback-token")
class PayBillCallbackViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.callback_token = "test-callback-token"

        self.validation_url = reverse("mpesa-paybill-validation")
        self.confirmation_url = reverse("mpesa-paybill-confirmation")

        self.payload = {
            "TransactionType": "Pay Bill",
            "TransID": "QHX1234567",
            "TransTime": "20261221114500",
            "TransAmount": "500.00",
            "BusinessShortCode": "174379",
            "BillRefNumber": "SH-ABC123456789",
            "MSISDN": "254712345678",
        }

    def callback_url(self, url):
        return f"{url}?token={self.callback_token}"

    @patch("apps.payments.views.PayBillPaymentService.validate_callback")
    def test_validation_accepts_valid_payment(self, mock_validate):
        mock_validate.return_value = True

        response = self.client.post(
            self.callback_url(self.validation_url),
            self.payload,
            format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["ResultCode"], 0)
        mock_validate.assert_called_once()

    @patch("apps.payments.views.PayBillPaymentService.validate_callback")
    def test_validation_rejects_invalid_payment(self, mock_validate):
        mock_validate.return_value = False

        response = self.client.post(
            self.callback_url(self.validation_url),
            self.payload,
            format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data["ResultCode"], 0)
        mock_validate.assert_called_once()

    def test_validation_rejects_missing_callback_token(self):
        response = self.client.post(
            self.validation_url,
            self.payload,
            format="json"
        )

        self.assertEqual(response.status_code, 403)

    @patch("apps.payments.views.PayBillPaymentService.process_confirmation")
    def test_confirmation_processes_payment(self, mock_process):
        mock_process.return_value = True
        response = self.client.post(
            self.callback_url(self.confirmation_url),
            self.payload,
            format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["ResultCode"], 0)
        mock_process.assert_called_once()

    @patch("apps.payments.views.PayBillPaymentService.process_confirmation")
    def test_confirmation_acknowledges_unprocessed_callback(self, mock_process):
        mock_process.return_value = False

        response = self.client.post(
            self.callback_url(self.confirmation_url),
            self.payload,
            format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["ResultCode"], 0)
        mock_process.assert_called_once()

    def test_confirmation_rejects_missing_callback_token(self):
        response = self.client.post(
            self.confirmation_url,
            self.payload,
            format="json"
        )

        self.assertEqual(response.status_code, 403)

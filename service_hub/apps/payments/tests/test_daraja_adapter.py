from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.payments.models import Payment
from apps.payments.providers.base import PaymentInitiationRequest
from apps.payments.providers.daraja import DarajaAdapter
from apps.payments.providers.mpesa import MpesaError, MpesaRejectedError


class DarajaAdapterTests(SimpleTestCase):

    def setUp(self):
        self.request = PaymentInitiationRequest(
            payment_id=35,
            amount=Decimal("500.00"),
            currency="KES",
            method=Payment.Method.MPESA,
            phone_number="254712345678",
        )

    @patch(
        "apps.payments.providers.daraja.MpesaClient.initiate_stk_push"
    )
    def test_initiates_stk_push_and_normalizes_response(
        self,
        initiate_stk,
    ):
        initiate_stk.return_value = {
            "CheckoutRequestID": "ws_CO_test_123",
            "MerchantRequestID": "merchant_test_123",
            "ResponseCode": "0",
            "ResponseDescription": "Success",
        }

        result = DarajaAdapter.initiate(self.request)

        self.assertEqual(result.provider_code, "daraja")
        self.assertEqual(
            result.provider_reference,
            "ws_CO_test_123",
        )
        self.assertEqual(
            result.merchant_reference,
            "merchant_test_123",
        )
        self.assertEqual(result.result_code, "0")

        initiate_stk.assert_called_once_with(
            phone_number="254712345678",
            amount=Decimal("500.00"),
            account_reference="SH35",
            transaction_desc="Service Hub booking",
        )

    def test_rejects_unsupported_method(self):
        request = PaymentInitiationRequest(
            payment_id=35,
            amount=Decimal("500.00"),
            currency="KES",
            method=Payment.Method.CARD,
            phone_number="254712345678",
        )

        with self.assertRaises(MpesaError):
            DarajaAdapter.initiate(request)

    def test_rejects_unsupported_currency(self):
        request = PaymentInitiationRequest(
            payment_id=35,
            amount=Decimal("500.00"),
            currency="USD",
            method=Payment.Method.MPESA,
            phone_number="254712345678",
        )

        with self.assertRaises(MpesaError):
            DarajaAdapter.initiate(request)

    def test_rejects_missing_phone_number(self):
        request = PaymentInitiationRequest(
            payment_id=35,
            amount=Decimal("500.00"),
            currency="KES",
            method=Payment.Method.MPESA,
        )

        with self.assertRaises(MpesaError):
            DarajaAdapter.initiate(request)

    @patch(
        "apps.payments.providers.daraja.MpesaClient.initiate_stk_push"
    )
    def test_rejects_daraja_response_without_checkout_request_id(
        self,
        initiate_stk,
    ):
        initiate_stk.return_value = {
            "ResponseCode": "0",
            "ResponseDescription": "Success",
        }

        with self.assertRaises(MpesaError):
            DarajaAdapter.initiate(self.request)
    @patch(
        "apps.payments.providers.daraja.MpesaClient.initiate_stk_push"
    )
    def test_rejects_nonzero_daraja_response(self, initiate_stk):
        initiate_stk.return_value = {
            "CheckoutRequestID": "ws_CO_rejected",
            "MerchantRequestID": "merchant_rejected",
            "ResponseCode": "1",
            "ResponseDescription": "Rejected by Daraja",
        }

        with self.assertRaises(MpesaRejectedError):
            DarajaAdapter.initiate(self.request)

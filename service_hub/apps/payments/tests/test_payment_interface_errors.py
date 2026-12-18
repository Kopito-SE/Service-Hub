from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.payments.interfaces.payment_interface import (
    PaymentInterfaceError,
    initiate_mpesa_payment,
)
from apps.payments.providers.mpesa import (
    MpesaError,
    MpesaOutcomeUnknownError,
)

TARGET = "apps.payments.interfaces.payment_interface.MpesaPaymentService.initiate_payment"
KWARGS = dict(booking_id=1, amount=100, phone_number="254712345678", recorded_by=None)


class InitiateMpesaPaymentInterfaceTests(SimpleTestCase):
    @patch(TARGET)
    def test_allow_guest_is_passed_through(self, initiate):
        initiate.return_value = type(
            "P", (), dict(id=1, booking_id=1, amount=100, currency="KES",
                          method="mpesa", status="pending", recorded_by_id=None,
                          transaction_reference="", mpesa_receipt_number="",
                          phone_number="254712345678", checkout_request_id=None,
                          created_at=None)
        )()
        try:
            initiate_mpesa_payment(allow_guest=True, **KWARGS)
        except Exception:
            pass  # DTO shape is not under test here, only the pass-through
        self.assertTrue(initiate.call_args.kwargs["allow_guest"])

    @patch(TARGET, side_effect=MpesaError("Daraja is not configured"))
    def test_provider_errors_become_interface_errors(self, _):
        with self.assertRaises(PaymentInterfaceError) as ctx:
            initiate_mpesa_payment(**KWARGS)
        self.assertEqual(str(ctx.exception), "Daraja is not configured")
        self.assertFalse(ctx.exception.outcome_unknown)

    @patch(TARGET, side_effect=MpesaOutcomeUnknownError("timed out"))
    def test_unknown_outcome_is_flagged(self, _):
        with self.assertRaises(PaymentInterfaceError) as ctx:
            initiate_mpesa_payment(**KWARGS)
        self.assertTrue(ctx.exception.outcome_unknown)

    @patch(TARGET, side_effect=ValidationError({"amount": ["Too much."]}))
    def test_validation_errors_are_plain_text(self, _):
        with self.assertRaises(PaymentInterfaceError) as ctx:
            initiate_mpesa_payment(**KWARGS)
        self.assertEqual(str(ctx.exception), "Too much.")

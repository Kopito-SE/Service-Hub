from django.contrib.auth import get_user_model
from django.test import TestCase
from unittest.mock import patch

from apps.authentication.models import EmailVerificationOTP
from apps.authentication.services.password_change_service import PasswordChangeService
from apps.authentication.services.password_reset_service import PasswordResetService


User = get_user_model()


class PasswordResetOTPRequestTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="password-reset-user",
            email="reset@example.com",
            password="CorrectHorseBatteryStaple-42",
            is_active=True,
        )

    @patch("apps.authentication.services.email_service.send_authentication_email.delay")
    def test_request_reset_creates_otp_and_queues_one_email(self, send_email):
        with self.captureOnCommitCallbacks(execute=True):
            PasswordResetService.request_reset(email=self.user.email)

        otp = EmailVerificationOTP.objects.get(
            user=self.user,
            purpose=EmailVerificationOTP.Purpose.PASSWORD_RESET,
        )
        self.assertFalse(otp.is_used)
        send_email.assert_called_once()
        self.assertEqual(
            send_email.call_args.kwargs["recipient"],
            self.user.email,
        )


class PasswordChangeOTPRequestTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="password-change-user",
            email="change@example.com",
            password="CorrectHorseBatteryStaple-42",
            is_active=True,
        )

    @patch("apps.authentication.services.email_service.send_authentication_email.delay")
    def test_request_change_creates_otp_and_queues_one_email(self, send_email):
        with self.captureOnCommitCallbacks(execute=True):
            PasswordChangeService.request_change(
                user_id=self.user.pk,
                current_password="CorrectHorseBatteryStaple-42",
            )

        otp = EmailVerificationOTP.objects.get(
            user=self.user,
            purpose=EmailVerificationOTP.Purpose.PASSWORD_CHANGE,
        )
        self.assertFalse(otp.is_used)
        send_email.assert_called_once()
        self.assertEqual(
            send_email.call_args.kwargs["recipient"],
            self.user.email,
        )

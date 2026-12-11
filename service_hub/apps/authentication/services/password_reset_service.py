import hmac
import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from rest_framework.exceptions import ValidationError
from apps.authentication.models import EmailVerificationOTP
from apps.authentication.services.otp_service import OTPService
from apps.authentication.services.email_service import AuthenticationEmailService

User = get_user_model()
logger = logging.getLogger(__name__)

MAX_OTP_ATTEMPTS = 5


class PasswordResetService:

    @staticmethod
    def request_reset(*, email):
        user = User.objects.filter(email__iexact=email, is_active=True).first()

        if not user:
            # Do not reveal whether the email exists (anti-enumeration).
            return

        otp, code = OTPService.issue_and_send(
            user,
            purpose=EmailVerificationOTP.Purpose.PASSWORD_RESET,
        )

        def _send_email():
            try:
                AuthenticationEmailService.send_password_reset_email(
                    email=user.email,
                    otp=code,
                )
            except Exception:
                logger.exception(
                    "Failed to send password reset email to %s", user.email
                )

        transaction.on_commit(_send_email)

    @staticmethod
    def reset_password(*, email, otp, new_password):
        with transaction.atomic():
            user = (
                User.objects.select_for_update()
                .filter(email__iexact=email, is_active=True)
                .first()
            )

            if not user:
                raise ValidationError("Invalid or expired reset code")

            verification = (
                EmailVerificationOTP.objects.select_for_update()
                .filter(
                    user=user,
                    purpose=EmailVerificationOTP.Purpose.PASSWORD_RESET,
                    is_used=False,
                )
                .order_by("-created_at")
                .first()
            )

            if not verification or verification.is_expired():
                raise ValidationError("Invalid or expired reset code")

            if verification.attempt_count >= MAX_OTP_ATTEMPTS:
                verification.is_used = True

                verification.save(update_fields=["is_used"])
                raise ValidationError("OTP attempt limit reached")

            if not hmac.compare_digest(
                OTPService.hash_code(otp), verification.code_hash
            ):
                verification.attempt_count += 1
                if verification.attempt_count >= MAX_OTP_ATTEMPTS:
                    verification.is_used = True

                verification.save(update_fields=["attempt_count", "is_used"])
                raise ValidationError("Invalid or expired reset code.")


            validate_password(new_password, user=user)

            verification.is_used = True
            verification.save(update_fields=["is_used"])

            user.set_password(new_password)
            user.save(update_fields=["password"])
import hmac

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from rest_framework.exceptions import ValidationError
from apps.authentication.models import EmailVerificationOTP
from apps.authentication.services.otp_service import OTPService
from apps.authentication.services.token_service import (
    revoke_all_refresh_tokens
)

User = get_user_model()

MAX_OTP_ATTEMPTS = 5


class PasswordResetService:

    @staticmethod
    def request_reset(*, email):
        user = User.objects.filter(email__iexact=email, is_active=True).first()

        if not user:
            # Do not reveal whether the email exists (anti-enumeration).
            return

        OTPService.issue_and_send(
            user_id=user.pk,
            purpose=EmailVerificationOTP.Purpose.PASSWORD_RESET,
        )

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

            # A reset usually means the old password may be compromised.
            revoke_all_refresh_tokens(user)
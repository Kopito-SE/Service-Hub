import hmac

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.authentication.models import EmailVerificationOTP
from apps.authentication.services.otp_service import OTPService
from apps.authentication.services.email_service import AuthenticationEmailService

from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken
)

User = get_user_model()

class PasswordChangeService:
    MAX_ATTEMPTS = 5

    @staticmethod
    def request_change(*, user_id, current_password):
        user = User.objects.get(pk=user_id)

        if not user.check_password(current_password):
            raise ValidationError(
                {"current_password": "Current password is incorrect."}
            )

        otp, code = OTPService.create_verification_otp(
            user,
            purpose=EmailVerificationOTP.Purpose.PASSWORD_CHANGE
        )

        transaction.on_commit(
            lambda: AuthenticationEmailService.send_password_change_otp(
                email=user.email,
                otp=code
            )
        )

    @staticmethod
    def confirm_change(*, user_id, otp, new_password):
        validate_password(new_password)

        error = None

        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=user_id)

            verification = (
                EmailVerificationOTP.objects.select_for_update()
                .filter(
                    user=user,
                    purpose=EmailVerificationOTP.Purpose.PASSWORD_CHANGE,
                    is_used=False
                )
                .order_by("-created_at")
                .first()
            )
            if not verification or verification.is_expired():
                error = "Invalid or expired verification code."

            elif verification.attempt_count >= PasswordChangeService.MAX_ATTEMPTS:
                verification.is_used = True
                verification.save(update_fields=["is_used"])
                error = "Verification attempt limit reached."

            elif not hmac.compare_digest(
                OTPService.hash_code(otp), verification.code_hash
            ):
                verification.attempt_count += 1

                if verification.attempt_count >= PasswordChangeService.MAX_ATTEMPTS:
                    verification.is_used = True

                verification.save(
                    update_fields=["attempt_count", "is_used"]
                )
                error = "Invalid or expired verification code."

            else:
                if user.check_password(new_password):
                    error = "New password must differ from current password."
                else:
                    validate_password(new_password, user=user)

                    verification.is_used = True
                    verification.save(update_fields=["is_used"])

                    user.set_password(new_password)
                    user.save(update_fields=["password"])

                    # Revoke outstanding refresh tokens

                    outstanding = OutstandingToken.objects.filter(user=user)
                    blacklisted_ids = set(
                        BlacklistedToken.objects.filter(token__in=outstanding)
                        .values_list("token_id", flat=True)
                    )

                    new_blacklist = [
                        BlacklistedToken(token=token)
                        for token in outstanding
                        if token.id not in blacklisted_ids
                    ]

        if error:
            raise ValidationError(error)

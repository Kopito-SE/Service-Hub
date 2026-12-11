import hmac
from django.contrib.auth import get_user_model

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.authentication.models import EmailVerificationOTP
from apps.authentication.services.otp_service import OTPService

User = get_user_model()

class VerificationService:
    MAX_ATTEMPTS = 5

    @staticmethod
    def verify_email(*, email, otp):
        error = None

        with transaction.atomic():
            user = User.objects.select_for_update().filter(
                email__iexact=email
            ).first()

            if not user:
                error = "Invalid verification request."

            elif user.is_active:
                error = "Account is already verified."

            else:
                verification = (
                    EmailVerificationOTP.objects.select_for_update()
                    .filter(
                        user=user,
                        is_used=False,
                        purpose=EmailVerificationOTP.Purpose.EMAIL_VERIFICATION
                    )
                    .order_by("-created_at")
                    .first()
                )
                if not verification or verification.is_expired():
                    error = "Verification code is invalid or expired"

                elif verification.attempt_count >= VerificationService.MAX_ATTEMPTS:
                    verification.is_used = True
                    verification.save(update_fields=["is_used"])
                    error = "Verification attempt limit reached"

                elif not hmac.compare_digest(
                    OTPService.hash_code(otp), verification.code_hash
                ):
                    verification.attempt_count += 1

                    if verification.attempt_count >= VerificationService.MAX_ATTEMPTS:
                        verification.is_used = True

                    verification.save(
                        update_fields=["attempt_count", "is_used"]
                    )
                    error = "Invalid verification code"
                else:
                    verification.is_used = True
                    verification.save(update_fields=["is_used"])

                    user.is_active = True
                    user.save(update_fields=["is_active"])

        if error:
            raise ValidationError(error)

        return user

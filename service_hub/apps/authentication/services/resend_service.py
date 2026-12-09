from django.contrib.auth import get_user_model
from django.db import transaction

from apps.authentication.services.otp_service import OTPService
from apps.authentication.services.email_service import AuthenticationEmailService

User = get_user_model()

class ResendVerificationService:
    @staticmethod
    @transaction.atomic
    def resend(*, email):
        user = (
            User.objects.select_for_update()
            .filter(email__iexact=email, is_active=False)
            .first()
        )

        if not user:
            return

        otp, code = OTPService.create_verification_otp(user)

        transaction.on_commit(
            lambda: AuthenticationEmailService.send_verification_email(
                email=user.email,
                otp=code
            )
        )

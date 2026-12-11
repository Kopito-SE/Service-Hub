from django.contrib.auth import get_user_model
from django.db import transaction

from apps.authentication.services.otp_service import OTPService
from apps.authentication.services.email_service import AuthenticationEmailService

from apps.authentication.models import EmailVerificationOTP

User = get_user_model()

class RegistrationService:
    @staticmethod
    @transaction.atomic
    def register_user(*, username, email, password):
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            is_active=False
        )
        otp, code = OTPService.create_verification_otp(
            user,
            purpose=EmailVerificationOTP.Purpose.EMAIL_VERIFICATION
        )

        transaction.on_commit(
            lambda: AuthenticationEmailService.send_verification_email(
                email=user.email,
                otp=code,
            )
        )

        return user

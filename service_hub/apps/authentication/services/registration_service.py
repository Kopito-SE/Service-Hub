from django.contrib.auth import get_user_model
from django.db import transaction

from apps.authentication.services.otp_service import OTPService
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
        OTPService.issue_and_send(
            user_id=user.pk,
            purpose=EmailVerificationOTP.Purpose.EMAIL_VERIFICATION
        )

        return user

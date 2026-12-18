from django.contrib.auth import get_user_model
from django.db import transaction

from apps.authentication.services import OTPService
from apps.authentication.models import EmailVerificationOTP

User = get_user_model()

class ResendOTPService:
    @staticmethod
    @transaction.atomic
    def resend(*, email, purpose):
        # select_for_update() is only valid inside a transaction.
        user =  User.objects.select_for_update().filter(
                email__iexact=email,
                is_active=(purpose != EmailVerificationOTP.Purpose.EMAIL_VERIFICATION)
        ).first()

        if not user:
            return

        OTPService.issue_and_send(
            user_id=user.pk,
            purpose=purpose
        )
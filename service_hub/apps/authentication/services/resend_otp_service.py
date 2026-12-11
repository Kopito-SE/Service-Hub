from django.contrib.auth import get_user_model

from apps.authentication.services import OTPService
from apps.authentication.models import EmailVerificationOTP

from apps.authentication.models import EmailVerificationOTP

User = get_user_model()

class ResendOTPService:
    @staticmethod
    def resend(*, email, purpose):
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
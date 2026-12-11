import hashlib
import hmac
import secrets

from datetime import timedelta
from django.conf import settings
from django.utils import timezone

from rest_framework.exceptions import ValidationError
from django.db import transaction

from django.contrib.auth import get_user_model

from apps.authentication.models import EmailVerificationOTP
from apps.authentication.services import AuthenticationEmailService

User = get_user_model()

class OTPService:
    OTP_EXPIRY_MINUTES = 10
    RESEND_COOLDOWN_SECONDS = 60
    MAX_DAILY_OTP = 5

    @staticmethod
    def generate_code():
        return f"{secrets.randbelow(1_000_000):06d}"

    @staticmethod
    def hash_code(code):
        return hmac.new(
            settings.SECRET_KEY.encode(),
            code.encode(),
            hashlib.sha256,
        ).hexdigest()

    @classmethod
    @transaction.atomic
    def issue_and_send(cls , *, user_id, purpose):

        valid_purpose = {p for p in EmailVerificationOTP.Purpose.values}
        if purpose not in valid_purpose:
            raise ValueError(f"Unsupported OTP purpose: {purpose}")

        user = User.objects.select_for_update().get(pk=user_id)
        now = timezone.now()

        recent_otps = EmailVerificationOTP.objects.filter(
            user=user,
            purpose=purpose,
            created_at__gte=now - timedelta(hours=24)
        )

        if recent_otps.count() >= cls.MAX_DAILY_OTP:
            raise ValidationError(
                "OTP request limit reached. Try again later"
            )

        latest = (
            EmailVerificationOTP.objects.filter(
                user=user,
                purpose=purpose
            )
            .order_by("-created_at")
            .first()
        )

        if latest and (
            now - latest.created_at
        ).total_seconds() < cls.RESEND_COOLDOWN_SECONDS:
            raise ValidationError(
                "Please wait 60 seconds before requesting another code"
            )
        EmailVerificationOTP.objects.filter(
            user=user,
            purpose=purpose,
            is_used=False
        ).update(is_used=True)

        code = cls.generate_code()
        otp = EmailVerificationOTP.objects.create(
            user=user,
            purpose=purpose,
            code_hash=cls.hash_code(code),
            expires_at=now + timedelta(minutes=cls.OTP_EXPIRY_MINUTES)
        )
        transaction.on_commit(
            lambda: cls._send_email(
                email=user.email,
                code=code,
                purpose=purpose
            )
        )
        return otp, code

    @staticmethod
    def _send_email(*, email, code, purpose):
        if purpose == EmailVerificationOTP.Purpose.EMAIL_VERIFICATION:
            AuthenticationEmailService.send_verification_email(
                email=email,
                otp=code
            )

        elif purpose == EmailVerificationOTP.Purpose.PASSWORD_RESET:
            AuthenticationEmailService.send_password_reset_email(
                emaiil=email,
                otp=code
            )

        elif purpose == EmailVerificationOTP.Purpose.PASSWORD_CHANGE:
            AuthenticationEmailService.send_password_change_otp(
                email=email,
                otp=code
            )

        else:
            raise ValueError("Unsupported OTP Purpose")
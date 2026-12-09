import hashlib
import hmac
import secrets
from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from apps.authentication.models import EmailVerificationOTP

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
    def  create_verification_otp(cls, user, *, purpose):
        now = timezone.now()

        recent_otps = EmailVerificationOTP.objects.filter(
            user=user,
            purpose=purpose,
            created_at__gte=now - timedelta(hours=24)
        )
        if recent_otps.count() >= cls.MAX_DAILY_OTP:
            raise ValidationError(
                "OTP request limit reached. Try again later."
            )

        latest = recent_otps.order_by("-created_at").first()

        if latest and (
            now - latest.created_at
        ).total_seconds() < cls.RESEND_COOLDOWN_SECONDS:
            raise ValidationError(
                "Please wait before requesting another verification code."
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
            expires_at = now + timedelta(minutes=cls.OTP_EXPIRY_MINUTES)
        )
        return otp, code

from django.contrib.auth import get_user_model
from django.db import transaction

from rest_framework.exceptions import ValidationError

from apps.authentication.services.otp_service import OTPService
from apps.authentication.models import EmailVerificationOTP

User = get_user_model()

class RegistrationService:
    @staticmethod
    @transaction.atomic
    def register_user(*, username, email, password):

        username = username.strip()
        email = email.strip().lower()

        #Check if there is an account registered with the wmail
        user = (
            User.objects.select_for_update()
            .filter(email__iexact=email)
            .first()
        )

        if user and user.is_active:
            raise ValidationError({
                "email": "An account with this email already exists. Please log in"
            })

        username_conflict = User.objects.filter(
            username__iexact=username
        )

        if user:
            username_conflict = username_conflict.exclude(pk=user.pk)

        if username_conflict.exists():
            raise ValidationError({
                "username": "This username is already taken"
            })

        # Existing Pending registration
        if user:
            user.username = username
            user.set_password(password)
            user.save(update_fields=["username", "password"])

        else:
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
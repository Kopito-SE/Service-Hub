from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authentication.models import EmailVerificationOTP
from apps.authentication.services.otp_service import OTPService
from apps.authentication.services.password_change_service import PasswordChangeService
from apps.authentication.services.password_reset_service import PasswordResetService
from apps.authentication.services.token_service import revoke_all_refresh_tokens

User = get_user_model()


class TokenRevocationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="revoke-user", email="revoke@example.com", password="Old-pass-4821!"
        )
        self.other = User.objects.create_user(
            username="revoke-other", email="other@example.com", password="Other-pass-4821!"
        )
        self.tokens = [RefreshToken.for_user(self.user) for _ in range(2)]
        self.other_token = RefreshToken.for_user(self.other)

    def blacklisted_for(self, user):
        return BlacklistedToken.objects.filter(token__user=user).count()

    def test_revokes_every_outstanding_token_for_the_user_only(self):
        revoke_all_refresh_tokens(self.user)

        self.assertEqual(self.blacklisted_for(self.user), 2)
        self.assertEqual(self.blacklisted_for(self.other), 0)

    def test_is_idempotent(self):
        revoke_all_refresh_tokens(self.user)
        revoke_all_refresh_tokens(self.user)
        self.assertEqual(self.blacklisted_for(self.user), 2)

    def test_password_change_revokes_sessions(self):
        # The list of tokens to revoke used to be built and then discarded.
        _otp, code = OTPService.issue_and_send(
            user_id=self.user.pk, purpose=EmailVerificationOTP.Purpose.PASSWORD_CHANGE
        )

        PasswordChangeService.confirm_change(
            user_id=self.user.pk, otp=code, new_password="Brand-new-pass-9137!"
        )

        self.assertEqual(self.blacklisted_for(self.user), 2)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Brand-new-pass-9137!"))

    def test_password_reset_revokes_sessions(self):
        _otp, code = OTPService.issue_and_send(
            user_id=self.user.pk, purpose=EmailVerificationOTP.Purpose.PASSWORD_RESET
        )

        PasswordResetService.reset_password(
            email=self.user.email, otp=code, new_password="Reset-pass-7342!"
        )

        self.assertEqual(self.blacklisted_for(self.user), 2)
        self.assertEqual(self.blacklisted_for(self.other), 0)

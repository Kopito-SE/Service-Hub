from .logout_view import LogoutView
from .registration_views import (
    RegistrationView,
    EmailVerificationView,
    ResendVerificationView
)
from .token_views import RefreshView, LoginView
from .password_reset_views import (
    PasswordResetConfirmView,
    PasswordResetRequestView
)

from .password_change_views import (
    PasswordChangeRequestView,
    PasswordChangeConfirmView
)

__all__ = [
    "LogoutView",
    "RegistrationView",
    "EmailVerificationView",
    "ResendVerificationView",
    "RefreshView",
    "LoginView",
    "PasswordResetRequestView",
    "PasswordResetConfirmView",
    "PasswordChangeConfirmView",
    "PasswordChangeRequestView"
]
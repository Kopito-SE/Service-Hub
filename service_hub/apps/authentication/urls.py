from django.urls import path
from apps.authentication.views import (
    RegistrationView,
    EmailVerificationView,
    LoginView,
    RefreshView,
    LogoutView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
    PasswordChangeRequestView,
    PasswordChangeConfirmView
)

from apps.authentication.views.resend_otp_view import (
    ResendEmailVerificationView,
    ResendPasswordResetView,
    ResendPasswordChangeView,
)

urlpatterns = [
    path(
        "register/",
        RegistrationView.as_view(),
        name="register"
    ),

    path(
        "verify-email/",
        EmailVerificationView.as_view(),
        name="verify-email"
    ),

    path(
        "resend-verification/",
         ResendEmailVerificationView.as_view(),
         name="resend-verification"
    ),

    path(
        "login/",
        LoginView.as_view(),
        name="login"
    ),

    path(
        "refresh/",
         RefreshView.as_view(),
         name="token-refresh"
    ),

    path(
        "logout/",
         LogoutView.as_view(),
         name="logout"
    ),

    path(
        "password-reset/request/",
         PasswordResetRequestView.as_view(),
         name="password-reset-request"
    ),

    path(
        "password-reset/resend/",
        ResendPasswordResetView.as_view(),
        name="password-reset-resend"
    ),

    path(
        "password-reset/confirm/",
         PasswordResetConfirmView.as_view(),
         name="password-reset-confirm"
    ),

    path(
        "password-change/request/",
         PasswordChangeRequestView.as_view(),
         name="password-change-request"
    ),

    path(
        "password-change/resend/",
        ResendPasswordChangeView.as_view(),
        name="password-change-resent"
    ),

    path(
        "password-change/confirm/",
         PasswordChangeConfirmView.as_view(),
         name="password-change-confirm"
    ),
]
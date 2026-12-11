from django.urls import path
from apps.authentication.views import (
    RegistrationView,
    EmailVerificationView,
    ResendVerificationView,
    LoginView,
    RefreshView,
    LogoutView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
    PasswordChangeRequestView,
    PasswordChangeConfirmView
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

    path("resend-verification/",
         ResendVerificationView.as_view(),
         name="resend-verification"
    ),

    path(
        "login/",
        LoginView.as_view(),
        name="login"
    ),

    path("refresh/",
         RefreshView.as_view(),
         name="token-refresh"
    ),

    path("logout/",
         LogoutView.as_view(),
         name="logout"
    ),

    path("password-reset/request/",
         PasswordResetRequestView.as_view(),
         name="password-reset-request"
    ),

    path("password-reset/confirm/",
         PasswordResetConfirmView.as_view(),
         name="password-reset-confirm"
    ),

    path("password-change/request/",
         PasswordChangeRequestView.as_view(),
         name="password-change-request"
    ),

    path("password-change/confirm/",
         PasswordChangeConfirmView.as_view(),
         name="password-change-confirm"
    ),
]
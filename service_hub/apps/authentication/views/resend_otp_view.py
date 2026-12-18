from django.contrib.auth import get_user_model
from rest_framework import status

from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from rest_framework.views import APIView

from apps.authentication.models import EmailVerificationOTP
from apps.authentication.services.otp_service import OTPService

User = get_user_model()

class ResendOTPView(APIView):
    otp_purpose = None
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_otp"

    def post(self, request):
        email = request.data.get("email")

        if not email:
            return Response(
                {"detail": "Email is required."},
                status=status.HTTP_400_BAD_REQUEST
            )
        user = User.objects.filter(email__iexact=email).first()

        if user and self._eligible_user(user):
            OTPService.issue_and_send(
                user_id=user.pk,
                purpose=self.otp_purpose
            )

        return Response(
            {
                "detail": (
                    "If the account is eligible, a verification code will be sent"
                )
            },
            status=status.HTTP_200_OK
        )
    def _eligible_user(self, user):
        return True

class ResendEmailVerificationView(ResendOTPView):
    otp_purpose = EmailVerificationOTP.Purpose.EMAIL_VERIFICATION

    def _eligible_user(self, user):
        return not user.is_active

class ResendPasswordResetView(ResendOTPView):
    otp_purpose = EmailVerificationOTP.Purpose.PASSWORD_RESET

    def  _eligible_user(self, user):
        return user.is_active

class ResendPasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        OTPService.issue_and_send(
            user_id=request.user.pk,
            purpose=EmailVerificationOTP.Purpose.PASSWORD_CHANGE
        )
        return Response(
            {"detail": "If eligible, a verification code will be sent."},
            status=status.HTTP_200_OK,
        )


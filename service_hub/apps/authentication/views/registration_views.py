from apps.authentication.serializers import ResendVerificationSerializer
from apps.authentication.services.resend_service import (
    ResendVerificationService,
)
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.serializers import (
    RegistrationSerializer,
    EmailVerificationSerializer,
)
from apps.authentication.services.verification_service import (
    VerificationService,
)


class RegistrationView(generics.CreateAPIView):
    serializer_class = RegistrationSerializer
    permission_classes = [AllowAny]
    authentication_classes = []


class EmailVerificationView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = EmailVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        VerificationService.verify_email(
            email=serializer.validated_data["email"],
            otp=serializer.validated_data["otp"],
        )

        return Response(
            {"detail": "Email verified successfully."},
            status=status.HTTP_200_OK,
        )


class ResendVerificationView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ResendVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        ResendVerificationService.resend(
            email=serializer.validated_data["email"]
        )

        return Response(
            {
                "detail": (
                    "If an unverified account exists, "
                    "a verification email may be sent."
                )
            },
            status=status.HTTP_200_OK,
        )
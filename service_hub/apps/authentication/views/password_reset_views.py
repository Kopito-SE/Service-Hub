from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from rest_framework.views import APIView
from apps.authentication.serializers import (
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer
)
from apps.authentication.services.password_reset_service import(
    PasswordResetService
)

class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        PasswordResetService.request_reset(
            email=serializer.validated_data["email"]
        )
        return Response(
            {
                "detail": (
                    "If an eligible account exists, a reset code will be send"

                )
            },
            status=status.HTTP_200_OK
        )

class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        PasswordResetService.reset_password(
            **serializer.validated_data
        )

        return Response(
            {"detail": "Password reset successfully."},
            status=status.HTTP_200_OK,
        )
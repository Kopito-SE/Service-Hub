from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.serializers import (
    PasswordChangeRequestSerializer,
    PasswordChangeConfirmSerializer
)

from apps.authentication.services.password_change_service import (
    PasswordChangeService
)

class PasswordChangeRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        PasswordChangeService.request_change(
            user_id=request.user.pk,
            **serializer.validated_data
        )

        return Response(
            {"detail": "Verification code sent to your registered email."},
            status=status.HTTP_200_OK
        )

class PasswordChangeConfirmView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        PasswordChangeService.confirm_change(
            user_id=request.user.pk,
            **serializer.validated_data
        )

        return Response(
            {
                "detail": (
                    "Password changed successfully. "
                    "Please log in again."
                )
            },
            status=status.HTTP_200_OK
        )
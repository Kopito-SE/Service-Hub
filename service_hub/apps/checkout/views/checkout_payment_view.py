from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.checkout.serializers import CheckoutPaymentSerializer
from apps.checkout.services.checkout_payment_service import (
    CheckoutPaymentService
)

class CheckoutPaymentView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkout_pay"

    def post(self, request, checkout_id):
        serializer = CheckoutPaymentSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)
        guest_token = request.headers.get(
            "X-Guest-Checkout-Token"
        )

        user = (
            request.user
            if request.user.is_authenticated
            else None
        )
        result = CheckoutPaymentService.initiate_mpesa_payment(
            checkout_id=checkout_id,
            phone_number=serializer.validated_data["phone_number"],
            user=user,
            guest_access_token=guest_token
        )

        payment = result.payment
        return Response(
            {
                "checkout_id": str(result.checkout_id),
                "booking_id": result.booking_id,
                "payment": {
                    "id": payment.id,
                    "amount": str(payment.amount),
                    "status": payment.status,
                    "method": payment.method
                },
                "message": "STK Push initiation accepted."
            },
            status=status.HTTP_202_ACCEPTED
        )

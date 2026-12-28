from rest_framework import status
from rest_framework.permissions import AllowAny

from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from rest_framework.exceptions import ValidationError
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

class CheckoutPayBillPaymentView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkout_pay"

    def post(self, request, checkout_id):
        guest_token = request.headers.get(
            "X-Guest-Checkout-Token"
        )

        user = (
            request.user
            if request.user.is_authenticated
            else None
        )

        result = CheckoutPaymentService.initiate_paybill_payment(
            checkout_id=checkout_id,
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
                    "method": payment.method,
                    "mpesa_channel": payment.mpesa_channel,
                    "paybill_number": payment.paybill_number,
                    "account_reference": payment.account_reference
                },
                "message": (
                    "PayBill payment instructions generated. "
                    "Complete payment using the supplied details."
                )
            },
            status=status.HTTP_202_ACCEPTED
        )

class CheckoutPaymentStatusView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkout_pay"

    def get(self, request, checkout_id, payment_id):
        guest_access_token = request.headers.get(
            "X-Guest-Checkout-Token"
        )

        user = (
            request.user
            if request.user and request.user.is_authenticated
            else None
        )

        try:
            payment = CheckoutPaymentService.get_payment_status(
                checkout_id=checkout_id,
                payment_id=payment_id,
                user=user,
                guest_access_token=guest_access_token
            )

        except ValidationError as exc:
            return Response(
                {"detail": exc.detail},
                status=status.HTTP_400_BAD_REQUEST
            )

        return Response(
            {
                "payment_id": payment.id,
                "booking_id": payment.booking_id,
                "amount": str(payment.amount),
                "status": payment.status,
                "method": payment.method
            },
            status=status.HTTP_200_OK
        )
import hmac
import logging
from django.conf import settings
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, NotFound
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from apps.bookings.interfaces import (
    BookingInterfaceError,
    get_booking,
    get_accessible_booking_ids
)
from .models import Payment
from .providers.mpesa import MpesaClient
from .serializers import (
    BookingPaymentSummarySerializer,
    PaymentCreateSerializer,
    PaymentReversalCreateSerializer,
    PaymentReversalSerializer,
    PaymentSerializer,
    PaymentStatusSerializer,
    MpesaInitiateSerializer,
    PayBillInitiateSerializer
)
from .services import PaymentService, MpesaPaymentService, PayBillPaymentService

logger = logging.getLogger(__name__)

class PaymentViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        user = self.request.user

        if not user.is_authenticated:
            return Payment.objects.none()

        booking_ids = get_accessible_booking_ids(
            user_id=user.pk
        )

        return Payment.objects.filter(
            booking_id__in=booking_ids
        )

    def get_serializer_class(self):
        if self.action == "create":
            return PaymentCreateSerializer

        if self.action == "set_status":
            return PaymentStatusSerializer

        if self.action == "reverse":
            return PaymentReversalCreateSerializer

        return PaymentSerializer

    def list(self, request):
        payment = self.get_queryset()
        serializer = PaymentSerializer(payment, many=True)
        return Response(serializer.data)

    def retrieve(self, request, pk=None):
        payment = self.get_queryset().filter(pk=pk).first()
        if payment is None:
            raise NotFound("Payment not found.")

        return Response(PaymentSerializer(payment).data)

    def create(self, request):
        serializer = PaymentCreateSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        payment = serializer.save()

        return Response(
            PaymentSerializer(payment).data,
            status=status.HTTP_201_CREATED
        )



    @action(detail=False, methods=["post"], url_path="mpesa/initiate")
    def initiate_mpesa(self, request):
        serializer = MpesaInitiateSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        payment = serializer.save()

        return Response(
            PaymentSerializer(payment).data,
            status=status.HTTP_201_CREATED
        )
    @action(detail=False, methods=["post"], url_path="mpesa/paybill/initiate")
    def initiate_paybill(self, request):
        serializer = PayBillInitiateSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)
        payment = serializer.save()

        response_data = PaymentSerializer(payment).data

        response_data.update({
            "mpesa_channel": payment.mpesa_channel,
            "account_reference": payment.account_reference,
            "paybill_number": MpesaClient.c2b_shortcode(),
        })

        return Response(
            response_data,
            status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=["post"], url_path="mpesa/status")
    def mpesa_status(self, request, pk=None):
        """Reconcile a pending M-Pesa payment with Daraja before retrying."""
        payment = self.get_queryset().filter(pk=pk).first()

        if payment is None:
            raise NotFound("Payment not found.")

        if payment.method != Payment.Method.MPESA:
            raise ValidationError({
                "payment": "Only M-Pesa payments can be reconciled with Daraja."
            })

        if payment.status == Payment.Status.PENDING:
            MpesaPaymentService.reconcile_pending_payment(payment)
            payment.refresh_from_db()

        return Response(PaymentSerializer(payment).data)

    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request, pk=None):
        payment = self.get_queryset().filter(pk=pk).first()

        if payment is None:
            raise NotFound("Payment not found.")

        serializer = PaymentStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        payment = PaymentService.change_payment_status(
            payment_id=payment.pk,
            new_status=serializer.validated_data["status"],
            user=request.user
        )

        return Response(PaymentSerializer(payment).data)


    @action(detail=True, methods=["post"], url_path="reverse")
    def reverse(self, request, pk=None):
        payment = self.get_queryset().filter(pk=pk).first()

        if payment is None:
            raise NotFound("Payment not Found.")

        serializer = PaymentReversalCreateSerializer(
            data=request.data,
            context={
                "request": request,
                "payment_id": payment.pk
            },
        )
        serializer.is_valid(raise_exception=True)
        reversal = serializer.save()

        return Response(
            PaymentReversalSerializer(reversal).data,
            status=status.HTTP_201_CREATED
        )




    @action(detail=False, methods=["get"], url_path="booking-summary")
    def booking_summary(self, request):
        booking_id = request.query_params.get("booking_id")

        if not booking_id:
            raise ValidationError({
                "booking_id": "This query parameter is required."
            })

        try:
            booking = get_booking(booking_id=int(booking_id))

        except (BookingInterfaceError, ValueError, TypeError):
            raise NotFound("Booking not found")

        summary = PaymentService.get_booking_payment_summary(
            booking=booking,
            user=request.user
        )

        return Response(
            BookingPaymentSummarySerializer(summary).data
        )

@method_decorator(csrf_exempt, name="dispatch")
class MpesaCallbackView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        # Daraja does not sign callbacks. When MPESA_CALLBACK_TOKEN is set,
        # only requests carrying it (as ?token= on the registered callback
        # URL) are accepted, so strangers cannot forge payment results.
        expected = getattr(settings, "MPESA_CALLBACK_TOKEN", "")
        if expected and not hmac.compare_digest(
            request.query_params.get("token", ""), expected
        ):
            logger.warning("M-Pesa callback rejected: bad or missing token.")
            return Response(
                {"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN
            )

        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Invalid callback payload."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            processed = MpesaPaymentService.process_callback(request.data)

        except Exception:
            logger.exception("Unexpected error processing M-Pesa callback.")

            return Response(
                {"detail": "Callback processing failed"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        if not processed:
            logger.warning("M-Pesa callback was not processed.")

        return Response(
            {"ResultCode": 0, "ResultDesc": "Accepted"},
            status=status.HTTP_200_OK
        )


class MpesaC2BCallbackBaseView(APIView):
    """
    Shared security and payload handling for M-Pesa C2B callbacks.
    """
    authentication_classes = []
    permission_classes = [AllowAny]

    def verify_callback_token(self, request):
        expected = getattr(settings, "MPESA_CALLBACK_TOKEN", "")

        if not expected:
            logger.error("MPESA_CALLBACK_TOKEN is not configured.")
            return False

        supplied = request.query_params.get("token", "")
        return hmac.compare_digest(supplied, expected)

    def validate_payload(self, request):
        if not isinstance(request.data, dict):
            return False

        return True

@method_decorator(csrf_exempt, name="dispatch")
class MpesaPayBillValidationView(MpesaC2BCallbackBaseView):
    """
    Safaricom C2B validation callback.
    """
    def post(self, request):
        if not self.verify_callback_token(request):
            logger.warning("PayBill validation rejected: invalid token.")
            return Response(
                {"ResultCode": 1, "ResultDesc": "Forbidden"},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not  self.validate_payload(request):
            return Response(
                {"ResultCode": 1, "ResultDesc": "Invalid payload"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            valid = PayBillPaymentService.validate_callback(request.data)

        except Exception:
            logger.exception("Unexpected error during PayBill validation.")
            return Response(
                {"ResultCode": 1, "ResultDesc": "Validation failed"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        if not valid:
            logger.warning("M-Pesa PayBill transaction rejected during validation.")
            return Response({
                "ResultCode": 1,
                "ResultDesc": "Invalid account reference or payment amount."
            })

        return Response({
            "ResultCode": 0,
            "ResultDesc": "Accepted"
        })

@method_decorator(csrf_exempt, name="dispatch")
class MpesaPayBillConfirmationView(MpesaC2BCallbackBaseView):
    """Safaricom C2B confirmation callback."""
    def post(self, request):
        if not self.verify_callback_token(request):
            logger.warning("PayBill confirmation rejected: invalid token.")
            return Response(
                {"ResultCode": 1, "ResultDesc": "Forbidden"},
                status=status.HTTP_403_FORBIDDEN
            )

        if not self.validate_payload(request):
            return Response(
                {"ResultCode": 1, "ResultDesc": "Invalid payload"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            processed = PayBillPaymentService.process_confirmation(
                request.data
            )

        except Exception:
            logger.exception(
                "Unexpected error processing PayBill confirmation."
            )

            return Response(
                {"Response": 1, "ResultDesc": "Processing failed"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        if not processed:
            logger.warning(
                "PayBill confirmation was not processed automatically. "
                "Manual reconciliation may be required."
            )

        # Acknowledge the callback. Failed automatic processing is logged
        # for reconciliation rather than inviting endless callback retries

        return Response({
            "ResultCode": 0,
            "ResultDesc": "Accepted"
        })
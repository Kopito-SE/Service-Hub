from rest_framework.routers import DefaultRouter
from .views import (
    PaymentViewSet,
    MpesaCallbackView,
    MpesaPayBillValidationView,
    MpesaPayBillConfirmationView
)
from django.urls import path, include

router = DefaultRouter()
router.register("payment", PaymentViewSet, basename="payment")

urlpatterns = [
    path(
        "payments/payment/callback/",
        MpesaCallbackView.as_view(),
        name="payment-callback"
    ),
    path("", include(router.urls)),
    path(
        "payments/paybill/validation/",
        MpesaPayBillValidationView.as_view(),
        name="mpesa-paybill-validation",
    ),
    path(
        "payments/paybill/confirmation/",
        MpesaPayBillConfirmationView.as_view(),
        name="mpesa-paybill-confirmation",
    )
]

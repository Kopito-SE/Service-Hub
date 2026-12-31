from django.urls import path
from .views.guest_checkout_view import (
    GuestCheckoutCreateAPIView
)
from .views.authenticated_checkout_view import (
    AuthenticatedCheckoutCreateAPIView
)

from apps.checkout.views.checkout_payment_view import (
    CheckoutPaymentView,
    CheckoutPayBillPaymentView,
    CheckoutPaymentStatusView
)

urlpatterns = [
    path(
        "guest/",
        GuestCheckoutCreateAPIView.as_view(),
        name="guest-checkout-create",
    ),
    path(
        "",
        AuthenticatedCheckoutCreateAPIView.as_view(),
        name="authenticated-checkout-create",

    ),
    path(
        "<uuid:checkout_id>/pay/",
        CheckoutPaymentView.as_view(),
        name="checkout-payment",
    ),
    path(
        "<uuid:checkout_id>/paybill/",
        CheckoutPayBillPaymentView.as_view(),
        name="checkout-paybill-payment"
    ),
    path(
        "<uuid:checkout_id>/payments/<int:payment_id>/status/",
        CheckoutPaymentStatusView.as_view(),
        name="checkout-payment-status"
    ),
]

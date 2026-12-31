from dataclasses import dataclass
from django.utils import timezone

from rest_framework.exceptions import ValidationError

from apps.checkout.models import Checkout
from apps.checkout.services.checkout_service import CheckoutService

from apps.payments.interfaces.payment_interface import (
    PaymentInterfaceError,
    initiate_mpesa_payment,
    initiate_paybill_payment as create_paybill_payment,
    get_payment,
    get_payment_summary_for_checkout
)

@dataclass(frozen=True)
class CheckoutPaymentDTO:
    checkout_id: object  # UUID
    booking_id: int
    payment: object

class CheckoutPaymentService:

    @staticmethod
    def initiate_mpesa_payment(
            *,
            checkout_id,
            phone_number,
            user=None,
            guest_access_token=None
    ):
        # Retrieve and Authorize the checkout
        if guest_access_token is not None:

            if user is not None:
                raise ValidationError(
                    "User either authenticated or guest access"
                )

            checkout = CheckoutService.verify_guest_access(
                checkout_id=checkout_id,
                access_token=guest_access_token
            )

            recorded_by=None
            allow_guest=True

        else:
            if not user or not user.is_authenticated:
                raise ValidationError(
                    "Authenticated or guest checkout access is required"
                )

            try:
                checkout = Checkout.objects.get(
                    pk=checkout_id,
                    customer_id=user.pk,
                    guest_customer_id__isnull=True
                )

            except Checkout.DoesNotExist as exc:
                raise ValidationError(
                    "Checkout session could not be found"
                ) from exc

            recorded_by = user
            allow_guest = False

        # Checkout lifecycle Validation
        if checkout.status not in {Checkout.Status.PENDING,Checkout.Status.PARTIALLY_PAID}:
            raise ValidationError(
                "This checkout cannot accept payments"
            )

        if timezone.now() >= checkout.expires_at:
            raise ValidationError(
                "This checkout has expired"
            )

        # Payments remains the source of Truth for balances
        try:
            summary = get_payment_summary_for_checkout(
                booking_id=checkout.booking_id
            )

        except PaymentInterfaceError as exc:
            raise ValidationError(
                "Unable to retrieve the outstanding balance"
            ) from exc

        if summary.booking_price != checkout.amount_due:
            raise ValidationError(
                "Checkout amount does not match booking price"
            )

        if summary.outstanding_balance <= 0:
            raise ValidationError(
                "There is no outstanding balance."
            )

        # Initiate payment through the Payments Public Interface
        try:
            payment = initiate_mpesa_payment(
                booking_id=checkout.booking_id,
                amount=summary.outstanding_balance,
                phone_number=phone_number,
                recorded_by=recorded_by,
                allow_guest=allow_guest
            )

        except PaymentInterfaceError as exc:
            if getattr(exc, "outcome_unknown", False):
                raise ValidationError(
                    "We couldn't confirm that the M-Pesa request reached "
                    "Safaricom. If a prompt appears on your phone, approve "
                    "it. Otherwise wait a minute and try again."
                ) from exc

            raise ValidationError(
                str(exc) or "Unable to initiate M-Pesa payment."
            ) from exc

        return CheckoutPaymentDTO(
            checkout_id=checkout.pk,
            booking_id=checkout.booking_id,
            payment=payment
        )

    @staticmethod
    def initiate_paybill_payment(
            *,
            checkout_id,
            user=None,
            guest_access_token=None
    ):
        # Authorize checkout and retrieve outstanding balance
        (
            checkout,
            recorded_by,
            allow_guest,
            summary
        ) = CheckoutPaymentService._authorize_checkout_payment(
            checkout_id=checkout_id,
            user=user,
            guest_access_token=guest_access_token
        )

        # Create PayBill payment through the Payment Interface.
        try:
            payment = create_paybill_payment(
                booking_id=checkout.booking_id,
                amount=summary.outstanding_balance,
                recorded_by=recorded_by,
                allow_guest=allow_guest
            )

        except PaymentInterfaceError as exc:
            raise ValidationError(
                str(exc) or "Unable to initiate PayBill Payment."
            ) from exc

        return CheckoutPaymentDTO(
            checkout_id=checkout.pk,
            booking_id=checkout.booking_id,
            payment=payment
        )

    @staticmethod
    def _authorize_checkout_payment(
            *,
            checkout_id,
            user=None,
            guest_access_token=None
    ):
        if guest_access_token is not None:
            if user is not None:
                raise ValidationError(
                    "User either authentication or guest access"
                )

            checkout = CheckoutService.verify_guest_access(
                checkout_id=checkout_id,
                access_token=guest_access_token
            )

            recorded_by = None
            allow_guest = True

        else:
            if not user or not user.is_authenticated:
                raise ValidationError(
                    "Authenticated or guest checkout access is required"
                )

            try:
                checkout = Checkout.objects.get(
                    pk=checkout_id,
                    customer_id=user.pk,
                    guest_customer_id__isnull=True
                )
            except Checkout.DoesNotExist as exc:
                raise ValidationError(
                    "Checkout session could not be found"
                ) from exc

            recorded_by = user
            allow_guest = False

        if checkout.status not in {
            Checkout.Status.PENDING,
            Checkout.Status.PARTIALLY_PAID
        }:
            raise ValidationError(
                "This checkout cannot accept payments"
            )

        if timezone.now() >= checkout.expires_at:
            raise ValidationError(
                "This checkout has expired"
            )

        try:
            summary = get_payment_summary_for_checkout(
                booking_id=checkout.booking_id
            )

        except PaymentInterfaceError as exc:
            raise ValidationError(
                "Unable to retrieve the outstanding balance"
            ) from exc

        if summary.booking_price != checkout.amount_due:
            raise ValidationError(
                "Checkout amount does match booking price"
            )

        if summary.outstanding_balance <= 0:
            raise ValidationError(
                "There is no outstanding balance."
            )

        return checkout, recorded_by, allow_guest, summary

    @staticmethod
    def get_payment_status(
            *,
            checkout_id,
            payment_id,
            user=None,
            guest_access_token=None
    ):
        """
        Retrieve payment status after verifying access to its checkout.
        Guest authorization uses the existing checkout access token.
        Authenticated customers must own the checkout.

        """
        # Authorize access to the checkout.
        if guest_access_token is not None:
            if user is not None:
                raise ValidationError(
                    "Use either authenticated or guest checkout access."
                )

            checkout = CheckoutService.verify_guest_access(
                checkout_id=checkout_id,
                access_token=guest_access_token
            )

        else:
            if not user or not user.is_authenticated:
                raise ValidationError(
                    "Authenticated or guest checkout access is required."
                )

            try:
                checkout = Checkout.objects.get(
                    pk=checkout_id,
                    customer_id=user.pk,
                    guest_customer_id__isnull=True
                )

            except Checkout.DoesNotExist as exc:
                raise ValidationError(
                    "Checkout session could not be found."
                ) from exc

        # Retrieve the payment.
        try:
            payment = get_payment(payment_id=payment_id)

        except PaymentInterfaceError as exc:
            raise ValidationError(
                "Payment could not be found for this checkout."
            ) from exc

        if (
            payment is None
            or payment.booking_id != checkout.booking_id
        ):
            raise ValidationError(
                "Payment could not be found for this checkout."
            )

        return payment

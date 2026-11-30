from apps.payments.models import Payment

from .base import (
    PaymentInitiationRequest,
    ProviderInitiationResult
)
from .mpesa import MpesaClient, MpesaError

from apps.payments.utils.phone import normalize_phone_number
class DarajaAdapter:
    """
    Adapts Service Hub payment request to Safaricom Daraja.
    Currently supports M-Pesa STK Push
    """
    provider_code = "daraja"

    supported_methods = (
        Payment.Method.MPESA
    )
    @staticmethod
    def initiate(request: PaymentInitiationRequest) -> ProviderInitiationResult:
        if request.method not in DarajaAdapter.supported_methods:
            raise MpesaError(
                "Daraja does not support the requested payment method."
            )

        if request.currency != "KES":
            raise MpesaError(
                "Daraja STK Push currently supports KES only."
            )

        if not request.phone_number:
            raise MpesaError(
                "A Phone number is required for M-Pesa STK Push"
            )

        result = MpesaClient.initiate_stk_push(
            phone_number=normalize_phone_number(request.phone_number),
            amount=request.amount,
            account_reference=f"SH{request.payment_id}",
            transaction_desc="Service Hub booking"
        )

        checkout_request_id = result.get("CheckoutRequestID")

        if not checkout_request_id:
            raise MpesaError(
                "Daraja did not return a checkout request identifier."
            )

        response_code = str(result.get("ResponseCode", ""))

        if response_code != "0":
            raise MpesaError(
                result.get(
                    "ResponseDescription",
                    "Daraja rejected the STK Push request."
                )
            )
        return ProviderInitiationResult(
            provider_code=DarajaAdapter.provider_code,
            provider_reference=checkout_request_id,
            merchant_reference=result.get(
                "MerchantRequestID",
                ""
            ),
            result_code=response_code,
            description=result.get(
                "ResponseDescription",
                "STK Push request accepted"
            )[:255],
        )


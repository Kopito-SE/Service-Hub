from apps.payments.models import Payment

from .base import (
    PaymentInitiationRequest,
    ProviderInitiationResult,
)
from .mpesa import (
    MpesaClient,
    MpesaError,
    MpesaRejectedError,
    MpesaOutcomeUnknownError,
)
from apps.payments.utils.phone import normalize_phone_number


class DarajaAdapter:
    """
    Adapts Service Hub payment requests to Safaricom Daraja.
    Currently supports M-Pesa STK Push.
    """

    provider_code = "daraja"
    supported_methods = (Payment.Method.MPESA,)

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
                "A phone number is required for M-Pesa STK Push."
            )

        try:
            normalized_phone = normalize_phone_number(request.phone_number)
        except ValueError as exc:
            raise MpesaError(str(exc)) from exc

        result = MpesaClient.initiate_stk_push(
            phone_number=normalized_phone,
            amount=request.amount,
            account_reference=f"SH{request.payment_id}",
            transaction_desc="Service Hub booking",
        )

        response_code = str(result.get("ResponseCode", ""))
        if response_code and response_code != "0":
            raise MpesaRejectedError(
                str(
                    result.get(
                        "ResponseDescription",
                        "Daraja rejected the STK Push request.",
                    )
                )[:255]
            )

        checkout_request_id = result.get("CheckoutRequestID")
        if not checkout_request_id:
            raise MpesaOutcomeUnknownError(
                "Daraja accepted the STK request but did not return a checkout request identifier."
            )

        return ProviderInitiationResult(
            provider_code=DarajaAdapter.provider_code,
            provider_reference=checkout_request_id,
            merchant_reference=result.get("MerchantRequestID", ""),
            result_code=response_code or "0",
            description=result.get(
                "ResponseDescription",
                "STK Push request accepted",
            )[:255],
        )

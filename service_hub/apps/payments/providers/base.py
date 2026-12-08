from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

@dataclass(frozen=True)
class PaymentInitiationRequest:
    """Provider-neutral information required to initiate a payment."""
    payment_id: int
    amount: Decimal
    currency: str
    method: str
    phone_number: str | None = None

@dataclass(frozen=True)
class ProviderInitiationResult:
    """Normalize response returned by any payment provider."""
    provider_code: str
    provider_reference: str
    merchant_reference: str
    result_code: str
    description: str

class PaymentProvider(Protocol):
    """
    Contract that every Payment Provider adapters must Implement.
    """
    provider_code: str
    supported_methods: tuple[str, ...]

    def initiate(self, request: PaymentInitiationRequest) -> ProviderInitiationResult:
        """Initiate a payment with the external provider."""
        ...
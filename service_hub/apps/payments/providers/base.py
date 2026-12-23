from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Protocol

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
    """Normalized response returned by a payment provider."""

    provider_code: str
    provider_reference: str
    merchant_reference: str
    result_code: str
    description: str

@dataclass(frozen=True)
class PaymentQueryRequest:
    """Provider-neutral information required to query a payment."""

    payment_id: int
    provider_reference: str
    merchant_reference: str = ""

class ProviderPaymentStatus(str, Enum):
    """Normalized payment statuses returned by providers."""

    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"

@dataclass(frozen=True)
class ProviderQueryResult:
    """Normalized result of querying an external payment."""

    provider_code: str
    provider_reference: str
    status: ProviderPaymentStatus
    result_code: str
    description: str
    transaction_reference: str = ""

class PaymentProvider(Protocol):
    """
    Contract implemented by external payment provider adapters.

    Provider adapters translate between Service Hub's payment
    operations and the provider's own API.
    """

    provider_code: str
    supported_methods: tuple[str, ...]

    def initiate(
        self,
        request: PaymentInitiationRequest,
    ) -> ProviderInitiationResult:
        """Initiate a payment with the external provider."""
        ...

    def query(
        self,
        request: PaymentQueryRequest,
    ) -> ProviderQueryResult:
        """Retrieve the current status of an initiated payment."""
        ...

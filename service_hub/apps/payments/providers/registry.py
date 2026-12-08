from apps.payments.providers.base import PaymentProvider
from apps.payments.providers.daraja import DarajaAdapter

class PaymentProviderRegistryError(Exception):
    """Raised when a payment provider cannot be resolved."""

class PaymentProviderRegistry:
    """
    Register for payment provider adapters.
    Providers are registered by their provider_code
    """
    def __init__(self):
        self._providers: dict[str, PaymentProvider] = {}

    def register(self, provider: PaymentProvider) -> None:
        provider_code = provider.provider_code.lower()

        if provider_code in self._providers:
            raise PaymentProviderRegistryError(
                f"Provider '{provider_code}' is already registered."
            )

        self._providers[provider_code] = provider

    def get_provider(self, provider_code: str) -> PaymentProvider:
        normalized_code = provider_code.lower()

        provider = self._providers.get(normalized_code)

        if provider is None:
            raise PaymentProviderRegistryError(
                f"Payment provider '{normalized_code}' is not registered."
            )
        return provider

payment_provider_registry = PaymentProviderRegistry()
payment_provider_registry.register(DarajaAdapter())

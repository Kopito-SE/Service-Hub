from django.test import SimpleTestCase
from apps.payments.providers.registry import (
    PaymentProviderRegistry,
    PaymentProviderRegistryError,
    payment_provider_registry
)
from apps.payments.providers.daraja import DarajaAdapter

class PaymentProviderRegistryTests(SimpleTestCase):

    # 1.
    def test_provider_is_registered(self):
        provider = payment_provider_registry.get_provider("daraja")
        self.assertIsInstance(provider, DarajaAdapter)

    # 2.
    def test_provider_lookup_is_case_insensitive(self):
        provider = payment_provider_registry.get_provider("DARAJA")

        self.assertIsInstance(provider, DarajaAdapter)

    # 3.
    def test_unknown_provider_raises_error(self):
        with self.assertRaises(PaymentProviderRegistryError):
            payment_provider_registry.get_provider("unknown")

    # 4.
    def test_registry_provider(self):
        registry = PaymentProviderRegistry()
        provider = DarajaAdapter()

        registry.register(provider)

        self.assertIs(registry.get_provider("daraja"), provider)

    # 5.
    def test_duplicate_provider_registration_is_rejected(self):
        registry = PaymentProviderRegistry()

        registry.register(DarajaAdapter())

        with self.assertRaises(PaymentProviderRegistryError):
            registry.register(DarajaAdapter())
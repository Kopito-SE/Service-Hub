from django.test import SimpleTestCase


class EventsInterfaceExportsTests(SimpleTestCase):
    def test_all_names_in___all___exist(self):
        # A missing comma once fused two names into "BookingConfirmedBookingCancelled",
        # which broke ``from apps.events.interfaces import *``.
        import apps.events.interfaces as module

        for name in module.__all__:
            self.assertTrue(hasattr(module, name), name)
        self.assertIn("BookingConfirmed", module.__all__)
        self.assertIn("BookingCancelled", module.__all__)

    def test_star_import_works(self):
        namespace = {}
        exec("from apps.events.interfaces import *", namespace)
        self.assertIn("BookingCancelled", namespace)


class AuthViewsExportsTests(SimpleTestCase):
    def test_star_import_works(self):
        namespace = {}
        exec("from apps.authentication.views import *", namespace)
        self.assertIn("ResendEmailVerificationView", namespace)

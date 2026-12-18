import uuid

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.events.models import EventDelivery, EventOutbox
from apps.events.retry_service import retry_dead_delivery

User = get_user_model()


class RetryClearsLeaseTests(TestCase):
    def test_manual_retry_clears_a_stale_processing_token(self):
        # The service assigned ``process_token`` (a typo), so a stale
        # ``processing_token`` survived the reset.
        admin = User.objects.create_user(username="lease-admin", is_staff=True)
        event = EventOutbox.objects.create(
            event_type="apps.events.events.BookingCreated",
            payload={"booking_id": 1},
            status=EventOutbox.Status.DEAD,
        )
        delivery = EventDelivery.objects.create(
            event=event,
            handler_key="apps.notifications.handlers.handle_booking_created",
            status=EventDelivery.Status.DEAD,
            attempts=5,
            max_attempts=5,
            processing_token=uuid.uuid4(),
        )

        retry_dead_delivery(delivery_id=delivery.pk, requested_by=admin, reason="Fixed upstream")

        delivery.refresh_from_db()
        self.assertIsNone(delivery.processing_token)

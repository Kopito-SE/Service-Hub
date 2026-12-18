from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.notifications.models import Notification

User = get_user_model()


class NotificationListChannelTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="chan-user", email="chan@example.com", password="pw-12345"
        )
        common = dict(
            recipient=self.user,
            event_type=Notification.EventType.BOOKING_CREATED,
            subject="Booking received",
            message="Your booking was received.",
        )
        self.in_app = Notification.objects.create(
            channel=Notification.Channel.IN_APP,
            status=Notification.Status.SENT,
            sent_at=timezone.now(),
            **common,
        )
        self.email = Notification.objects.create(
            channel=Notification.Channel.EMAIL,
            recipient_email="chan@example.com",
            status=Notification.Status.PENDING,
            **common,
        )
        self.client.force_authenticate(user=self.user)

    def test_only_in_app_notifications_are_listed(self):
        response = self.client.get(reverse("notification-list"))

        ids = [n["id"] for n in response.data]
        self.assertEqual(ids, [self.in_app.pk])

    def test_message_body_is_exposed(self):
        response = self.client.get(reverse("notification-list"))
        self.assertEqual(response.data[0]["message"], "Your booking was received.")

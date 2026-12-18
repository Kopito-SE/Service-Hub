from django.utils import timezone

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.notifications.models import Notification
from apps.notifications.serializers import NotificationSerializer

class NotificationViewSet(ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        # Users can only retrieve their own notifications. Only the in-app
        # channel is listed: every email notification has an in-app twin,
        # and email copies are never "read", so listing them duplicated each
        # notification and left the unread count stuck.
        return Notification.objects.filter(
            recipient=self.request.user,
            channel=Notification.Channel.IN_APP,
        )

    @action(detail=True, methods=["post"], url_path="read")
    def mark_as_read(self, request, pk=None):
        notification = self.get_object()

        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=["read_at", "updated_at"])

        return Response(
            self.get_serializer(notification).data,
            status=status.HTTP_200_OK
        )


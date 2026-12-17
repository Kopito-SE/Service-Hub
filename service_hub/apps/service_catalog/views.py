from rest_framework import generics
from rest_framework.permissions import AllowAny

from apps.service_catalog.models import Service
from apps.service_catalog.serializers import PublicServiceSerializer

class PublicBusinessServiceListView(generics.ListAPIView):
    """
    Public endpoint for browsing active service
    offered by an active business.
    """
    serializer_class = PublicServiceSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        business_id = self.kwargs["business_id"]

        return (
            Service.objects
            .filter(
                business_id=business_id,
                business__is_active=True,
                is_active=True
            )
            .order_by("name")
        )
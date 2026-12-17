from rest_framework import serializers
from apps.service_catalog.models import Service

class PublicServiceSerializer(serializers.ModelSerializer):

    class Meta:
        model = Service
        fields = (
            "id",
            "business",
            "name",
            "description",
            "price",
            "duration_minutes"
        )
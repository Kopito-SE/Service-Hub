from rest_framework import serializers
from apps.businesses.models import Business, StaffMember

class PublicStaffMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = StaffMember
        fields = (
            "id",
            "display_name",
        )

class PublicBusinessListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Business
        fields = (
            "id",
            "name",
            "category",
            "description",
            "address"
        )

class PublicBusinessDetailSerializer(serializers.ModelSerializer):
    staff_member = PublicStaffMemberSerializer(
        many=True,
        read_only=True
    )


    class Meta:
        model = Business
        fields = (
            "id",
            "name",
            "category",
            "description",
            "phone_number",
            "email",
            "address",
            "staff_members",
            "created_at",
            "updated_at"
        )
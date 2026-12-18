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
    # The related name on the model is ``staff_members``. The field used to be
    # declared as ``staff_member``, which does not exist on Business, so DRF
    # silently dropped it and no staff were ever returned.
    staff_members = serializers.SerializerMethodField()
    # Kept as an alias so existing clients that read ``staff_member`` work.
    staff_member = serializers.SerializerMethodField()

    def get_staff_members(self, obj):
        # Only active staff can be booked. Filter in Python so the
        # prefetch_related("staff_members") on the view is reused.
        active = [m for m in obj.staff_members.all() if m.is_active]
        return PublicStaffMemberSerializer(active, many=True).data

    def get_staff_member(self, obj):
        return self.get_staff_members(obj)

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
            "staff_member",
            "created_at",
            "updated_at"
        )
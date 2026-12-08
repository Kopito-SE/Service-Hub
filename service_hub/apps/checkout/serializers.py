from rest_framework import serializers
from apps.checkout.services.guest_checkout_service import (
    GuestCheckoutService
)
from apps.checkout.services.authenticated_checkout_service import (
    AuthenticatedCheckoutService
)

class GuestCheckoutSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    phone_number = serializers.CharField(max_length=20)

    business_id = serializers.IntegerField(min_value=1)
    service_id = serializers.IntegerField(min_value=1)

    staff_member_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True
    )
    start_time = serializers.DateTimeField()
    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default=""
    )

    def create(self, validated_data):
        return GuestCheckoutService.create_guest_checkout(
            **validated_data
        )

class AuthenticatedCheckoutSerializer(serializers.Serializer):
    business_id = serializers.IntegerField(min_value=1)
    service_id = serializers.IntegerField(min_value=1)

    staff_member_id = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True
    )

    start_time = serializers.DateTimeField()

    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )

    def create(self, validated_data):
        request = self.context["request"]

        return AuthenticatedCheckoutService.create_checkout(
            customer=request.user,
            **validated_data
        )

class CheckoutPaymentSerializer(serializers.Serializer):
    phone_number = serializers.CharField(
        max_length=20,
        trim_whitespace=True
    )

    def validate_phone_number(self, value):
        normalized = "".join(
            character for character in value
            if character.isdigit()
        )

        if normalized.startswith("0") and len(normalized) == 10:
            normalized = "254" + normalized[1:]

        elif normalized.startswith("7") and len(normalized) == 9:
            normalized = "254" + normalized

        elif normalized.startswith("1") and len(normalized) == 9:
            normalized = "254" + normalized

        if (
                len(normalized) != 12
                or not normalized.startswith("254")
                or normalized[3] not in "17"
        ):
            raise serializers.ValidationError(
                "Enter a valid Kenyan Mobile number."
            )

        return normalized


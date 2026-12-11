from rest_framework import serializers
from django.contrib.auth.password_validation import  validate_password

class PasswordChangeRequestSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)

class PasswordChangeConfirmSerializer(serializers.Serializer):
    otp = serializers.CharField(min_length=6, max_length=6)
    new_password = serializers.CharField(
        write_only=True,
        validators=[validate_password]
    )

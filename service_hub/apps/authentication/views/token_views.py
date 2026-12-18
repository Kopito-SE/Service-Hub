from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)
from apps.authentication.serializers.login_serializer import EmailLoginSerializer


class LoginView(TokenObtainPairView):
    serializer_class = EmailLoginSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth_login"

class RefreshView(TokenRefreshView):
    permission_classes = [AllowAny]
    authentication_classes = []
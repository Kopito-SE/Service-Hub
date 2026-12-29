from rest_framework.routers import DefaultRouter
from django.urls import path

from .views import (
    StaffTimeOffViewSet,
    StaffWorkingHoursViewSet,
    PublicBusinessAvailabilityView
)

router = DefaultRouter()

router.register(
    "working-hours",
    StaffWorkingHoursViewSet,
    basename="working-hours"
)

router.register(
    "time-off",
    StaffTimeOffViewSet,
    basename="staff-time-off"
)

urlpatterns = [
    path(
        "public/slots/",
        PublicBusinessAvailabilityView.as_view(),
        name="public-business-availability",
    ),
]

urlpatterns += router.urls

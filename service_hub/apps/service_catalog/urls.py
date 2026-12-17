from django.urls import path

from apps.service_catalog.views import (
   PublicBusinessServiceListView
)

urlpatterns = [
    path(
        "<int:business_id>/",
        PublicBusinessServiceListView.as_view(),
        name="public-business-list"
    ),
]
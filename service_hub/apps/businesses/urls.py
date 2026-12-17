from django.urls import path
from apps.businesses.views import (
   PublicBusinessListView,
   PublicBusinessDetailView,
)

urlpatterns = [
    path(
        "public/",
        PublicBusinessListView.as_view(),
        name="public-business-list"
    ),

    path(
        "public/<int:pk>/",
        PublicBusinessDetailView.as_view(),
        name="public-business-detail"
    ),
]
from django.db.models import Q
from rest_framework import generics
from rest_framework.permissions import AllowAny

from rest_framework.pagination import PageNumberPagination
from apps.businesses.models import Business
from apps.businesses.serializers import(
   PublicBusinessListSerializer,
   PublicBusinessDetailSerializer
)

class PublicBusinessPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50

class PublicBusinessListView(generics.ListAPIView):
    """
    Public endpoint for browsing active businesses
    """
    serializer_class = PublicBusinessListSerializer
    permission_classes = [AllowAny]
    pagination_class = PublicBusinessPagination

    def get_queryset(self):
        queryset = (
            Business.objects
            .filter(is_active=True)
            .order_by("-created_at")
        )

        category = self.request.query_params.get("category")
        search = self.request.query_params.get("search")

        if category:
            queryset = queryset.filter(category=category)

        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
                | Q(address__icontains=search)
            )

        return queryset

class PublicBusinessDetailView(generics.RetrieveAPIView):
    serializer_class = PublicBusinessDetailSerializer
    permission_classes = [AllowAny]

    queryset = (
        Business.objects
        .filter(is_active=True)
        .prefetch_related("staff_members")
    )

    lookup_field = "pk"

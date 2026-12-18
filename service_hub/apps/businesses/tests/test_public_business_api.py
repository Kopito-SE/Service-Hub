from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.businesses.models import Business, StaffMember

User = get_user_model()


class PublicBusinessDetailStaffTests(APITestCase):
    def setUp(self):
        owner = User.objects.create_user(username="pub-owner")
        self.business = Business.objects.create(owner=owner, name="Public Biz")
        self.active = StaffMember.objects.create(business=self.business, display_name="Amina")
        self.inactive = StaffMember.objects.create(
            business=self.business, display_name="Former Staff", is_active=False
        )

    def test_detail_lists_active_staff(self):
        response = self.client.get(reverse("public-business-detail", args=[self.business.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [m["display_name"] for m in response.data["staff_members"]], ["Amina"]
        )

    def test_inactive_staff_are_not_offered_for_booking(self):
        response = self.client.get(reverse("public-business-detail", args=[self.business.pk]))
        ids = [m["id"] for m in response.data["staff_members"]]
        self.assertIn(self.active.pk, ids)
        self.assertNotIn(self.inactive.pk, ids)

    def test_old_field_name_is_still_returned_as_an_alias(self):
        response = self.client.get(reverse("public-business-detail", args=[self.business.pk]))
        self.assertEqual(response.data["staff_member"], response.data["staff_members"])

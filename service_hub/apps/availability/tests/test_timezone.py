"""
Working hours are wall-clock times in the business's timezone (Kenya, UTC+3).
With TIME_ZONE = "UTC" a 09:30 appointment was compared as 06:30 and rejected
as "before opening", and appointments near midnight landed on the wrong day.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.availability.models import StaffWorkingHours
from apps.availability.services.availability_service import AvailabilityService
from apps.businesses.models import Business, StaffMember

User = get_user_model()
NAIROBI = ZoneInfo("Africa/Nairobi")


@override_settings(TIME_ZONE="Africa/Nairobi")
class WorkingHoursTimezoneTests(TestCase):
    def setUp(self):
        owner = User.objects.create_user(username="tz-owner")
        business = Business.objects.create(owner=owner, name="TZ Biz")
        self.staff = StaffMember.objects.create(business=business, display_name="Wanjiru")

        # A date well in the future; use its local weekday for the hours row.
        self.day = (timezone.localtime() + timedelta(days=10)).date()
        StaffWorkingHours.objects.create(
            staff_member=self.staff,
            weekday=self.day.weekday(),
            opening_time=time(9, 0),
            closing_time=time(17, 0),
        )

    def at(self, hour, minute=0):
        return datetime(self.day.year, self.day.month, self.day.day, hour, minute, tzinfo=NAIROBI)

    def validate(self, start):
        AvailabilityService.validate_staff_availability(
            staff_member_id=self.staff.pk,
            start_time=start,
            end_time=start + timedelta(hours=1),
        )

    def test_local_morning_appointment_is_inside_working_hours(self):
        self.validate(self.at(9, 30))  # 06:30 UTC; must not be rejected

    def test_before_local_opening_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.validate(self.at(7, 30))

    def test_after_local_closing_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.validate(self.at(16, 30))  # ends 17:30 local

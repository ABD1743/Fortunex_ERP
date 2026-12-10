"""Build the business calendar of a location (or of a company without an office calendar)."""

from __future__ import annotations

from datetime import date, time, timedelta
from uuid import UUID

from django.conf import settings
from django.db.models import Q

from fortunex.platform.tenancy.models import BusinessHoliday, Company, Location
from fortunex.shared_kernel.domain.business_calendar import BusinessCalendar

#: How far ahead holidays are loaded. Deadlines are at most ~60 business days away; a year
#: leaves ample room while keeping the query small.
HOLIDAY_WINDOW_DAYS = 400


def business_day_end() -> time:
    raw: str = settings.FORTUNEX.get("BUSINESS_DAY_END", "18:00")
    return time.fromisoformat(raw)


def calendar_for(
    *, group_id: UUID, location: Location | None, company: Company | None, from_date: date
) -> BusinessCalendar:
    """Calendar of ``location``; without one, Sat–Sun weekend, group holidays, company time zone."""
    holiday_filter = Q(location__isnull=True)
    if location is not None:
        holiday_filter |= Q(location=location)
    holidays = BusinessHoliday.objects.filter(
        holiday_filter,
        group_id=group_id,
        holiday_date__gte=from_date - timedelta(days=7),
        holiday_date__lte=from_date + timedelta(days=HOLIDAY_WINDOW_DAYS),
    ).values_list("holiday_date", flat=True)

    if location is not None:
        time_zone, weekend = location.timezone, location.weekend_days or None
    else:
        time_zone, weekend = (company.timezone if company else "UTC"), None
    return BusinessCalendar.build(
        time_zone=time_zone, weekend=weekend, holidays=list(holidays), day_end=business_day_end()
    )

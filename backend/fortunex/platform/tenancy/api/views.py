"""Tenancy endpoints. Companies and locations are read-only here (maintained by administrators);
business holidays are maintained by holders of ``tenancy.manage_calendar``."""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.serializers import BaseSerializer

from fortunex.platform.tenancy.api.serializers import (
    BusinessHolidaySerializer,
    CompanySerializer,
    LocationSerializer,
)
from fortunex.platform.tenancy.models import BusinessHoliday, Company, Location
from fortunex.platform.tenancy.permissions import MANAGE_CALENDAR
from fortunex.shared_kernel.api.permissions import requires_permission
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired, ValidationFailed


def _company_ids() -> tuple:
    ctx = current_context()
    return ctx.company_ids if ctx else ()


@extend_schema_view(list=extend_schema(tags=["tenancy"]), retrieve=extend_schema(tags=["tenancy"]))
class CompanyViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CompanySerializer

    def get_queryset(self) -> QuerySet[Company]:
        # RLS limits rows to the tenant group; the user sees only companies granted to them.
        return Company.objects.filter(id__in=_company_ids()).order_by("code")


@extend_schema_view(list=extend_schema(tags=["tenancy"]), retrieve=extend_schema(tags=["tenancy"]))
class LocationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = LocationSerializer

    def get_queryset(self) -> QuerySet[Location]:
        return Location.objects.filter(company_id__in=_company_ids(), is_active=True).order_by(
            "company__code", "code"
        )


@extend_schema_view(
    list=extend_schema(
        tags=["tenancy"],
        parameters=[
            OpenApiParameter("year", OpenApiTypes.INT),
            OpenApiParameter("location_id", OpenApiTypes.UUID),
        ],
    ),
    create=extend_schema(tags=["tenancy"]),
    destroy=extend_schema(tags=["tenancy"]),
)
class BusinessHolidayViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    """Holidays of the business calendar (SOP deadlines skip them). Group-wide when no office."""

    serializer_class = BusinessHolidaySerializer
    permission_classes = [requires_permission(MANAGE_CALENDAR, safe_methods_open=True)]

    def get_queryset(self) -> QuerySet[BusinessHoliday]:
        qs = BusinessHoliday.objects.order_by("holiday_date", "name")
        params = self.request.query_params
        year = params.get("year")
        if year:
            if not year.isdigit():
                raise ValidationFailed(details={"year": ["Must be a year such as 2027."]})
            qs = qs.filter(holiday_date__year=int(year))
        location_id = params.get("location_id")
        if location_id:
            qs = qs.filter(location_id=location_id) | qs.filter(location__isnull=True)
        return qs

    def perform_create(self, serializer: BaseSerializer) -> None:
        ctx = current_context()
        if ctx is None or ctx.group_id is None:
            raise AuthenticationRequired()
        location_id = serializer.validated_data.get("location_id")
        if (
            location_id
            and not Location.objects.filter(pk=location_id, company_id__in=ctx.company_ids).exists()
        ):
            raise ValidationFailed(details={"location_id": ["Unknown office."]})
        try:
            with transaction.atomic():
                serializer.save(group_id=ctx.group_id)
        except IntegrityError as exc:
            raise ValidationFailed(
                details={"holiday_date": ["This holiday is already in the calendar."]}
            ) from exc

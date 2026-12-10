"""Read-only tenancy endpoints. Companies and locations are maintained by administrators
(management commands now; Administration screens in week 2)."""

from __future__ import annotations

from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import viewsets

from fortunex.platform.tenancy.api.serializers import CompanySerializer, LocationSerializer
from fortunex.platform.tenancy.models import Company, Location
from fortunex.shared_kernel.application.context import current_context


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

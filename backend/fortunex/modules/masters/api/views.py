"""Master data API (guide docs/modules/master-data.md §5). Reads are open to signed-in users."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db.models import QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.modules.masters import services
from fortunex.modules.masters.api import serializers as s
from fortunex.modules.masters.domain.rules import PartyRole, PartyStatus, RateType
from fortunex.modules.masters.models import Currency, ExchangeRate, Party, Season
from fortunex.shared_kernel.api.permissions import requires_permission
from fortunex.shared_kernel.domain.errors import ValidationFailed

TAGS = ["masters"]
EDIT_PARTIES = "masters.edit_parties"
MERGE_PARTIES = "masters.merge_parties"
EDIT_SEASONS = "masters.edit_seasons"
MANAGE_CURRENCIES = "masters.manage_currencies"


def _choice(request: Request, name: str, allowed: set[str]) -> str:
    value = request.query_params.get(name, "").upper()
    if value and value not in allowed:
        raise ValidationFailed(details={name: [f"Must be one of {', '.join(sorted(allowed))}."]})
    return value


def _valid(serializer_class: type[Any], request: Request) -> dict[str, Any]:
    data = serializer_class(data=request.data)
    data.is_valid(raise_exception=True)
    return dict(data.validated_data)


def _detail(party: Party, code: int = status.HTTP_200_OK) -> Response:
    return Response(s.PartyDetailSerializer(party).data, status=code)


# --- reference data --------------------------------------------------------------------------------
class CountryListView(APIView):
    @extend_schema(tags=TAGS, responses=s.CountrySerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(s.CountrySerializer(services.countries(), many=True).data)


@extend_schema(tags=TAGS, parameters=[OpenApiParameter("active", OpenApiTypes.BOOL)])
class CurrencyListView(generics.ListAPIView):
    serializer_class = s.CurrencySerializer
    pagination_class = None

    def get_queryset(self) -> QuerySet[Currency]:
        active = self.request.query_params.get("active", "").lower() in ("1", "true", "yes")
        return services.currencies(active_only=active)


class CurrencyDetailView(APIView):
    permission_classes = [requires_permission(MANAGE_CURRENCIES, safe_methods_open=True)]

    @extend_schema(tags=TAGS, request=s.CurrencyUpdateSerializer, responses=s.CurrencySerializer)
    def patch(self, request: Request, code: str) -> Response:
        v = _valid(s.CurrencyUpdateSerializer, request)
        currency = services.update_currency(
            code, v["row_version"], name=v.get("name"), symbol=v.get("symbol"), is_active=v.get("is_active")
        )
        return Response(s.CurrencySerializer(currency).data)


@extend_schema(
    tags=TAGS,
    parameters=[
        OpenApiParameter("currency", OpenApiTypes.STR),
        OpenApiParameter("rate_type", OpenApiTypes.STR, enum=[t.value for t in RateType]),
    ],
)
class ExchangeRateListView(generics.ListCreateAPIView):
    serializer_class = s.ExchangeRateSerializer
    permission_classes = [requires_permission(MANAGE_CURRENCIES, safe_methods_open=True)]

    def get_queryset(self) -> QuerySet[ExchangeRate]:
        if getattr(self, "swagger_fake_view", False):
            return ExchangeRate.objects.none()
        return services.exchange_rates(
            currency=self.request.query_params.get("currency", "")[:3],
            rate_type=_choice(self.request, "rate_type", {t.value for t in RateType}),
        )

    @extend_schema(
        tags=TAGS, request=s.ExchangeRateCreateSerializer, responses={201: s.ExchangeRateSerializer}
    )
    def post(self, request: Request) -> Response:
        rate = services.add_exchange_rate(
            services.RateInput(**_valid(s.ExchangeRateCreateSerializer, request))
        )
        return Response(s.ExchangeRateSerializer(rate).data, status=status.HTTP_201_CREATED)


class ExchangeRateDetailView(APIView):
    permission_classes = [requires_permission(MANAGE_CURRENCIES, safe_methods_open=True)]

    @extend_schema(tags=TAGS, responses={204: None})
    def delete(self, request: Request, pk: UUID) -> Response:
        services.delete_exchange_rate(pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- parties ---------------------------------------------------------------------------------------
@extend_schema(
    tags=TAGS,
    parameters=[
        OpenApiParameter("role", OpenApiTypes.STR, enum=[r.value for r in PartyRole]),
        OpenApiParameter("status", OpenApiTypes.STR, enum=[st.value for st in PartyStatus]),
        OpenApiParameter("search", OpenApiTypes.STR, description="Code, name or tax id"),
    ],
)
class PartyListView(generics.ListCreateAPIView):
    serializer_class = s.PartyListSerializer
    permission_classes = [requires_permission(EDIT_PARTIES, safe_methods_open=True)]

    def get_queryset(self) -> QuerySet[Party]:
        if getattr(self, "swagger_fake_view", False):
            return Party.objects.none()
        return services.parties(
            role=_choice(self.request, "role", {r.value for r in PartyRole}),
            status=_choice(self.request, "status", {st.value for st in PartyStatus}),
            search=self.request.query_params.get("search", "")[:100],
        )

    @extend_schema(tags=TAGS, request=s.PartyCreateSerializer, responses={201: s.PartyDetailSerializer})
    def post(self, request: Request) -> Response:
        v = _valid(s.PartyCreateSerializer, request)
        confirm = v.pop("confirm_not_duplicate", False)
        party = services.create_party(services.PartyInput(**v), confirm_not_duplicate=confirm)
        return _detail(party, status.HTTP_201_CREATED)


class SimilarPartiesView(APIView):
    @extend_schema(
        tags=TAGS,
        parameters=[
            OpenApiParameter("name", OpenApiTypes.STR),
            OpenApiParameter("tax_id", OpenApiTypes.STR, description="KIND:VALUE, e.g. BIN:000123456"),
            OpenApiParameter("exclude", OpenApiTypes.UUID),
        ],
        responses=s.SimilarPartySerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        params = request.query_params
        taxes: dict[str, str] = {}
        for raw in params.getlist("tax_id")[:7]:
            kind, sep, value = raw.partition(":")
            if not sep:
                raise ValidationFailed(details={"tax_id": ["Use KIND:VALUE, e.g. BIN:000123456."]})
            taxes[kind] = value
        try:
            exclude = UUID(params["exclude"]) if params.get("exclude") else None
        except ValueError as exc:
            raise ValidationFailed(details={"exclude": ["Must be a UUID."]}) from exc
        matches = services.similar_parties(params.get("name", "")[:200], taxes, exclude=exclude)
        return Response(s.SimilarPartySerializer(matches, many=True).data)


class PartyDetailView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES, safe_methods_open=True)]

    @extend_schema(tags=TAGS, responses=s.PartyDetailSerializer)
    def get(self, request: Request, pk: UUID) -> Response:
        return _detail(services.get_party(pk))

    @extend_schema(tags=TAGS, request=s.PartyUpdateSerializer, responses=s.PartyDetailSerializer)
    def patch(self, request: Request, pk: UUID) -> Response:
        data = s.PartyUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        v = dict(data.validated_data)
        row_version = v.pop("row_version", None)
        if row_version is None:
            raise ValidationFailed(details={"row_version": ["This field is required."]})
        confirm = v.pop("confirm_not_duplicate", False)
        return _detail(services.update_party(pk, row_version, v, confirm_not_duplicate=confirm))


class PartySubmitView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.PartyRowVersionSerializer, responses=s.PartyDetailSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.PartyRowVersionSerializer, request)
        return _detail(services.submit_party(pk, v["row_version"]))


class PartyStatusView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.StatusChangeSerializer, responses=s.PartyDetailSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.StatusChangeSerializer, request)
        return _detail(services.change_status(pk, v["row_version"], v["status"], v["reason"]))


class PartyMergeView(APIView):
    permission_classes = [requires_permission(MERGE_PARTIES)]

    @extend_schema(tags=TAGS, request=s.MergeSerializer, responses=s.PartyDetailSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.MergeSerializer, request)
        return _detail(services.merge_party(pk, v["row_version"], v["into_party_id"], v["reason"]))


class FactoryProfileView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.FactoryProfileInputSerializer, responses=s.FactoryProfileSerializer)
    def put(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.FactoryProfileInputSerializer, request)
        profile = services.set_factory_profile(pk, services.FactoryProfileInput(**v))
        return Response(s.FactoryProfileSerializer(profile).data)


class SupplierProfileView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.SupplierProfileInputSerializer, responses=s.SupplierProfileSerializer)
    def put(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.SupplierProfileInputSerializer, request)
        profile = services.set_supplier_profile(pk, services.SupplierProfileInput(**v))
        return Response(s.SupplierProfileSerializer(profile).data)


class AddressListView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.AddressInputSerializer, responses={201: s.AddressSerializer})
    def post(self, request: Request, pk: UUID) -> Response:
        address = services.add_address(pk, services.AddressInput(**_valid(s.AddressInputSerializer, request)))
        return Response(s.AddressSerializer(address).data, status=status.HTTP_201_CREATED)


class AddressDetailView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.AddressUpdateSerializer, responses=s.AddressSerializer)
    def patch(self, request: Request, pk: UUID, item: UUID) -> Response:
        v = _valid(s.AddressUpdateSerializer, request)
        row_version = v.pop("row_version")
        address = services.update_address(pk, item, row_version, services.AddressInput(**v))
        return Response(s.AddressSerializer(address).data)

    @extend_schema(tags=TAGS, responses={204: None})
    def delete(self, request: Request, pk: UUID, item: UUID) -> Response:
        services.delete_address(pk, item)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ContactListView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.ContactInputSerializer, responses={201: s.ContactSerializer})
    def post(self, request: Request, pk: UUID) -> Response:
        contact = services.add_contact(pk, services.ContactInput(**_valid(s.ContactInputSerializer, request)))
        return Response(s.ContactSerializer(contact).data, status=status.HTTP_201_CREATED)


class ContactDetailView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.ContactUpdateSerializer, responses=s.ContactSerializer)
    def patch(self, request: Request, pk: UUID, item: UUID) -> Response:
        v = _valid(s.ContactUpdateSerializer, request)
        row_version = v.pop("row_version")
        contact = services.update_contact(pk, item, row_version, services.ContactInput(**v))
        return Response(s.ContactSerializer(contact).data)

    @extend_schema(tags=TAGS, responses={204: None})
    def delete(self, request: Request, pk: UUID, item: UUID) -> Response:
        services.delete_contact(pk, item)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CertificationListView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(
        tags=TAGS, request=s.CertificationInputSerializer, responses={201: s.CertificationSerializer}
    )
    def post(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.CertificationInputSerializer, request)
        cert = services.add_certification(pk, services.CertificationInput(**v))
        return Response(s.CertificationSerializer(cert).data, status=status.HTTP_201_CREATED)


class CertificationDetailView(APIView):
    permission_classes = [requires_permission(EDIT_PARTIES)]

    @extend_schema(tags=TAGS, request=s.CertificationUpdateSerializer, responses=s.CertificationSerializer)
    def patch(self, request: Request, pk: UUID, item: UUID) -> Response:
        v = _valid(s.CertificationUpdateSerializer, request)
        row_version = v.pop("row_version")
        cert = services.update_certification(pk, item, row_version, services.CertificationInput(**v))
        return Response(s.CertificationSerializer(cert).data)

    @extend_schema(tags=TAGS, responses={204: None})
    def delete(self, request: Request, pk: UUID, item: UUID) -> Response:
        services.delete_certification(pk, item)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- seasons ---------------------------------------------------------------------------------------
@extend_schema(
    tags=TAGS,
    parameters=[
        OpenApiParameter("year", OpenApiTypes.INT),
        OpenApiParameter("buyer", OpenApiTypes.UUID),
        OpenApiParameter("active", OpenApiTypes.BOOL),
        OpenApiParameter("search", OpenApiTypes.STR),
    ],
)
class SeasonListView(generics.ListCreateAPIView):
    serializer_class = s.SeasonSerializer
    permission_classes = [requires_permission(EDIT_SEASONS, safe_methods_open=True)]

    def get_queryset(self) -> QuerySet[Season]:
        if getattr(self, "swagger_fake_view", False):
            return Season.objects.none()
        params = self.request.query_params
        try:
            year = int(params["year"]) if params.get("year") else None
            buyer = UUID(params["buyer"]) if params.get("buyer") else None
        except ValueError as exc:
            raise ValidationFailed(details={"year": ["Check the year and buyer filters."]}) from exc
        active_raw = params.get("active", "").lower()
        active = (
            True
            if active_raw in ("1", "true", "yes")
            else False
            if active_raw in ("0", "false", "no")
            else None
        )
        return services.seasons(
            year=year, buyer_id=buyer, active=active, search=params.get("search", "")[:60]
        )

    @extend_schema(tags=TAGS, request=s.SeasonInputSerializer, responses={201: s.SeasonSerializer})
    def post(self, request: Request) -> Response:
        season = services.create_season(services.SeasonInput(**_valid(s.SeasonInputSerializer, request)))
        return Response(s.SeasonSerializer(season).data, status=status.HTTP_201_CREATED)


class SeasonDetailView(APIView):
    permission_classes = [requires_permission(EDIT_SEASONS, safe_methods_open=True)]

    @extend_schema(tags=TAGS, responses=s.SeasonSerializer)
    def get(self, request: Request, pk: UUID) -> Response:
        return Response(s.SeasonSerializer(services.get_season(pk)).data)

    @extend_schema(tags=TAGS, request=s.SeasonUpdateSerializer, responses=s.SeasonSerializer)
    def patch(self, request: Request, pk: UUID) -> Response:
        v = _valid(s.SeasonUpdateSerializer, request)
        row_version = v.pop("row_version")
        return Response(
            s.SeasonSerializer(services.update_season(pk, row_version, services.SeasonInput(**v))).data
        )

from __future__ import annotations

from typing import cast

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.platform.identity.models import User
from fortunex.platform.tenancy.api.serializers import CompanySerializer
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired


class MeSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    email = serializers.EmailField()
    display_name = serializers.CharField()
    job_title = serializers.CharField()
    group_id = serializers.UUIDField()
    active_company_id = serializers.UUIDField(allow_null=True)
    companies = CompanySerializer(many=True)


class MeView(APIView):
    """The signed-in user, the companies they can work in and the active company."""

    @extend_schema(responses=MeSerializer, operation_id="me_retrieve", tags=["identity"])
    def get(self, request: Request) -> Response:
        ctx = current_context()
        if ctx is None:  # cannot happen behind IsAuthenticated + RequestContextMiddleware
            raise AuthenticationRequired()
        user = cast(User, request.user)
        companies = Company.objects.filter(id__in=ctx.company_ids).order_by("code")
        data = MeSerializer(
            {
                "id": user.pk,
                "email": user.email,
                "display_name": user.display_name,
                "job_title": user.job_title,
                "group_id": user.group_id,
                "active_company_id": ctx.active_company_id,
                "companies": companies,
            }
        ).data
        return Response(data)

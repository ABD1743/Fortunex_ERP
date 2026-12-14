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
from fortunex.shared_kernel.application.authorization import access_summary
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired


class MyRoleSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()


class MyTeamSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField()


class MeSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    email = serializers.EmailField()
    display_name = serializers.CharField()
    job_title = serializers.CharField()
    group_id = serializers.UUIDField()
    active_company_id = serializers.UUIDField(allow_null=True)
    companies = CompanySerializer(many=True)
    roles = MyRoleSerializer(many=True, help_text="Roles that count in the active company")
    permissions = serializers.ListField(
        child=serializers.CharField(),
        help_text="Permissions in the active company. For menus and buttons: the server checks every call.",
    )
    teams = MyTeamSerializer(many=True, help_text="Business teams the person is a member of today")
    needs_attention = serializers.ListField(
        child=serializers.CharField(),
        help_text="Why the person may see nothing: no_company, no_role or no_team",
    )


class MeView(APIView):
    """The signed-in user, their companies, and what they may do in the active one."""

    @extend_schema(responses=MeSerializer, operation_id="me_retrieve", tags=["identity"])
    def get(self, request: Request) -> Response:
        ctx = current_context()
        if ctx is None:  # cannot happen behind IsAuthenticated + RequestContextMiddleware
            raise AuthenticationRequired()
        user = cast(User, request.user)
        access = access_summary(ctx)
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
                "roles": access.roles,
                "permissions": access.permissions,
                "teams": access.teams,
                "needs_attention": access.needs_attention,
            }
        ).data
        return Response(data)

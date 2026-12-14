from __future__ import annotations

from typing import cast

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from fortunex.platform.identity import password_sign_in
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
    email = serializers.EmailField(allow_null=True)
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


class SignInSerializer(serializers.Serializer):
    login = serializers.CharField(max_length=254, help_text="Employee ID or e-mail address")
    password = serializers.CharField(max_length=128, trim_whitespace=False)


class ChangePasswordSerializer(serializers.Serializer):
    login = serializers.CharField(max_length=254)
    password = serializers.CharField(max_length=128, trim_whitespace=False, help_text="The present one")
    new_password = serializers.CharField(max_length=128, trim_whitespace=False)


class SessionSerializer(serializers.Serializer):
    access_token = serializers.CharField(source="token")
    expires_at = serializers.DateTimeField()


def _session_response(session: password_sign_in.NewSession) -> Response:
    return Response(SessionSerializer(session).data, headers={"Cache-Control": "no-store"})


class _AnonymousView(APIView):
    """Called before there is a session. The password itself is the proof."""

    authentication_classes = ()
    permission_classes = (AllowAny,)
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "sign_in"


class SignInView(_AnonymousView):
    """Employee ID or e-mail, and password. ``password_change_required`` (403) asks for the next call."""

    @extend_schema(
        request=SignInSerializer, responses=SessionSerializer, operation_id="sign_in", tags=["identity"]
    )
    def post(self, request: Request) -> Response:
        body = SignInSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        session = password_sign_in.sign_in(body.validated_data["login"], body.validated_data["password"])
        return _session_response(session)


class ChangePasswordView(_AnonymousView):
    """Choose a password, with a first password or the present one. Ends every other session."""

    @extend_schema(
        request=ChangePasswordSerializer,
        responses=SessionSerializer,
        operation_id="change_password",
        tags=["identity"],
    )
    def post(self, request: Request) -> Response:
        body = ChangePasswordSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        session = password_sign_in.change_password(data["login"], data["password"], data["new_password"])
        return _session_response(session)


class SignOutView(APIView):
    """Ends the session of this call. Microsoft sessions end at Microsoft."""

    @extend_schema(request=None, responses={204: None}, operation_id="sign_out", tags=["identity"])
    def post(self, request: Request) -> Response:
        token = request.META.get("HTTP_AUTHORIZATION", "").partition(" ")[2].strip()
        password_sign_in.sign_out(token)
        return Response(status=status.HTTP_204_NO_CONTENT)

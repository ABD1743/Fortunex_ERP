"""Access API. Step 2 of the module has the list of teams; administration follows in step 4."""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.platform.access.models import BusinessTeam
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import AuthenticationRequired


class BusinessTeamSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessTeam
        fields = ("id", "code", "name", "product_focus")


class TeamListView(APIView):
    """The active teams by name, to choose from. Names only: not who is in them."""

    @extend_schema(tags=["access"], responses=BusinessTeamSerializer(many=True))
    def get(self, request: Request) -> Response:
        ctx = current_context()
        if ctx is None or ctx.group_id is None:
            raise AuthenticationRequired()
        teams = BusinessTeam.objects.filter(group_id=ctx.group_id, is_active=True).order_by("name")
        return Response(BusinessTeamSerializer(teams, many=True).data)

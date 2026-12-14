from __future__ import annotations

from uuid import UUID

from django.db.models import QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from fortunex.modules.hr import services
from fortunex.modules.hr.api.serializers import (
    DepartmentsSerializer,
    EmployeeSerializer,
    FirstPasswordSerializer,
)
from fortunex.modules.hr.models import Employee
from fortunex.modules.hr.permissions import ISSUE_PASSWORDS, VIEW_EMPLOYEES
from fortunex.shared_kernel.api.permissions import requires_permission


@extend_schema(
    tags=["hr"],
    parameters=[
        OpenApiParameter("search", str, description="Name, employee ID, e-mail or position"),
        OpenApiParameter("department", str),
        OpenApiParameter("login", str, enum=["yes", "no"]),
    ],
)
class EmployeeListView(generics.ListAPIView):
    """The employee register with the state of each login."""

    permission_classes = [requires_permission(VIEW_EMPLOYEES)]
    serializer_class = EmployeeSerializer

    def get_queryset(self) -> QuerySet[Employee]:
        if getattr(self, "swagger_fake_view", False):
            return Employee.objects.none()
        params = self.request.query_params
        return services.employees(
            params.get("search", ""), params.get("department", ""), params.get("login", "")
        )


class DepartmentListView(APIView):
    """The departments of the register, for the filter."""

    permission_classes = [requires_permission(VIEW_EMPLOYEES)]

    @extend_schema(tags=["hr"], responses=DepartmentsSerializer)
    def get(self, request: Request) -> Response:
        return Response({"departments": services.departments()})


class FirstPasswordView(APIView):
    """A new first password for an employee's login. Their old password stops working at once."""

    permission_classes = [requires_permission(ISSUE_PASSWORDS)]

    @extend_schema(tags=["hr"], request=None, responses=FirstPasswordSerializer)
    def post(self, request: Request, pk: UUID) -> Response:
        name, password, until = services.issue_first_password(pk)
        body = {"sign_in_name": name, "password": password, "valid_until": until}
        return Response(FirstPasswordSerializer(body).data, headers={"Cache-Control": "no-store"})

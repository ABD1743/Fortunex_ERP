"""The employee register and the logins of employees."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from django.db import transaction
from django.db.models import Q, QuerySet

from fortunex.modules.hr.models import Employee
from fortunex.modules.hr.notifications import tell_about_first_password
from fortunex.modules.hr.permissions import ISSUE_PASSWORDS, VIEW_EMPLOYEES
from fortunex.platform.identity import password_sign_in
from fortunex.platform.identity.models import User
from fortunex.shared_kernel.application.authorization import has_permission
from fortunex.shared_kernel.application.context import RequestContext, current_context
from fortunex.shared_kernel.domain.errors import AccessDenied, BusinessRuleViolation, NotFound


def _require(permission: str) -> RequestContext:
    ctx = current_context()
    if ctx is None or not has_permission(ctx, permission):
        raise AccessDenied()
    return ctx


def employees(search: str = "", department: str = "", login: str = "") -> QuerySet[Employee]:
    """``login``: ``yes`` for who has a login, ``no`` for who has none."""
    ctx = _require(VIEW_EMPLOYEES)
    rows = Employee.objects.filter(group_id=ctx.group_id, is_active=True).select_related(
        "reports_to", "user__credential"
    )
    for word in search.split():
        rows = rows.filter(
            Q(full_name__icontains=word)
            | Q(employee_no__istartswith=word)
            | Q(work_email__icontains=word)
            | Q(position__icontains=word)
        )
    if department:
        rows = rows.filter(department=department)
    if login in ("yes", "no"):
        rows = rows.filter(user__isnull=login == "no")
    return rows


def departments() -> list[str]:
    ctx = _require(VIEW_EMPLOYEES)
    rows = Employee.objects.filter(group_id=ctx.group_id, is_active=True).exclude(department="")
    return list(rows.order_by("department").values_list("department", flat=True).distinct())


@transaction.atomic
def issue_first_password(employee_id: UUID) -> tuple[str, str, datetime]:
    """(sign-in name, password, valid until), for a new colleague or a forgotten password. Shown once
    to the administrator who asked; the person is told."""
    ctx = _require(ISSUE_PASSWORDS)
    password_sign_in.require_enabled()
    row = Employee.objects.filter(pk=employee_id, group_id=ctx.group_id).select_related("user").first()
    if row is None:
        raise NotFound()
    if row.user is None:
        raise BusinessRuleViolation("This employee has no login yet.")
    if row.user_id == ctx.user_id:
        raise AccessDenied("Change your own password in the menu under your name.")
    password, until = password_sign_in.issue_first_password(row.user)
    by = User.objects.filter(pk=str(ctx.user_id)).values_list("display_name", flat=True).first()
    tell_about_first_password(row.user, by or "an administrator")
    return row.user.sign_in_name or row.user.email or "", password, until

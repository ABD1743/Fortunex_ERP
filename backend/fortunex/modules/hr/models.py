"""Employee register (schema ``hr``).

Only what the ERP needs to know who works here: no date of birth, identity papers, addresses, private
contacts or pay. Those come with the HR module proper, with their own permissions.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from fortunex.shared_kernel.infrastructure.models import GroupScopedModel, schema_table


class Employee(GroupScopedModel):
    employee_no = models.CharField(max_length=20, help_text="Employee ID, also used to sign in")
    full_name = models.CharField(max_length=200)
    position = models.CharField(max_length=120, blank=True, default="")
    department = models.CharField(max_length=120, blank=True, default="")
    section = models.CharField(max_length=120, blank=True, default="")
    employment_status = models.CharField(max_length=40, blank=True, default="")
    joined_on = models.DateField(null=True, blank=True)
    work_email = models.EmailField(
        max_length=254, blank=True, default="", help_text="May be shared by several employees"
    )
    reports_to = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="+", db_column="reports_to_id"
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="employee",
        db_column="user_id",
        help_text="Their login; empty for who does not use the ERP",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = schema_table("hr", "employee")
        ordering = ("full_name", "employee_no")
        constraints = [
            models.UniqueConstraint(fields=["group", "employee_no"], name="employee_no_uq"),
            models.CheckConstraint(
                condition=Q(employee_no__regex=r"^[A-Z0-9][A-Z0-9._-]*$"), name="employee_no_chk"
            ),
            models.CheckConstraint(condition=~Q(full_name=""), name="employee_name_chk"),
            models.CheckConstraint(condition=Q(work_email=Lower("work_email")), name="employee_email_lower"),
            models.CheckConstraint(
                condition=Q(reports_to__isnull=True) | ~Q(reports_to=models.F("id")),
                name="employee_not_own_manager",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.employee_no} {self.full_name}"

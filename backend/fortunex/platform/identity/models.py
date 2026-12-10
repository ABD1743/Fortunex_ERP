"""Users and their access to companies (schema ``adm``).

People sign in with Microsoft Entra ID only; Fortunex ERP never stores passwords. A user must be
provisioned (by an administrator or the Entra sync job) before a token is accepted: a valid
Microsoft token alone does not grant access.

Roles, permissions and data scopes (business team / customer) are added in week 2.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from fortunex.shared_kernel.infrastructure.models import BaseModel, GroupScopedModel, schema_table


class UserManager(BaseUserManager["User"]):
    def create_user(self, email: str, display_name: str, group: Any, **extra: Any) -> User:
        if not email:
            raise ValueError("email is required")
        user = self.model(
            email=self.normalize_email(email).lower(), display_name=display_name, group=group, **extra
        )
        user.set_unusable_password()
        user.save(using=self._db)
        return user


class User(AbstractBaseUser, GroupScopedModel):
    entra_object_id = models.UUIDField(null=True, blank=True, help_text="Entra ID 'oid' claim")
    email = models.EmailField(max_length=254, unique=True)  # stored lower-case (CHECK below)
    display_name = models.CharField(max_length=200)
    job_title = models.CharField(max_length=120, blank=True, default="")
    is_active = models.BooleanField(default=True)
    is_service_account = models.BooleanField(default=False)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["display_name"]

    objects = UserManager()

    class Meta:
        db_table = schema_table("adm", "user")
        constraints = [
            models.UniqueConstraint(
                "entra_object_id", condition=Q(entra_object_id__isnull=False), name="user_entra_oid_uq"
            ),
            models.CheckConstraint(condition=Q(email=Lower("email")), name="user_email_lowercase"),
        ]

    def __str__(self) -> str:
        return f"{self.display_name} <{self.email}>"


class UserCompanyAccess(BaseModel):
    """Which selling entities a user may work in. Drives ``app.company_ids`` for RLS."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="company_access", db_column="user_id"
    )
    company = models.ForeignKey(
        "tenancy.Company", on_delete=models.PROTECT, related_name="+", db_column="company_id"
    )
    is_default = models.BooleanField(default=False)
    valid_from = models.DateField(default=date.today)
    valid_to = models.DateField(null=True, blank=True)

    class Meta:
        db_table = schema_table("adm", "user_company_access")
        constraints = [
            models.UniqueConstraint("user", "company", name="uca_user_company_uq"),
            models.UniqueConstraint("user", condition=Q(is_default=True), name="uca_one_default_per_user"),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gte=models.F("valid_from")),
                name="uca_valid_range",
            ),
        ]

    def is_valid_on(self, day: date) -> bool:
        return self.valid_from <= day and (self.valid_to is None or day <= self.valid_to)

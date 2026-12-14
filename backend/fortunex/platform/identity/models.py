"""Users and their access to companies (schema ``adm``).

People sign in with Microsoft Entra ID or, where it is switched on, with their employee ID and a
password (``password_sign_in``). Either way a user must be provisioned first: a valid Microsoft token
alone does not grant access. What a person may do comes from the access module.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from fortunex.shared_kernel.domain.ids import new_id
from fortunex.shared_kernel.infrastructure.models import BaseModel, GroupScopedModel, schema_table


class UserManager(BaseUserManager["User"]):
    def create_user(self, email: str | None, display_name: str, group: Any, **extra: Any) -> User:
        if not (email or extra.get("sign_in_name")):
            raise ValueError("an e-mail or a sign-in name is required")
        address = self.normalize_email(email).lower() if email else None
        user = self.model(email=address, display_name=display_name, group=group, **extra)
        user.set_unusable_password()
        user.save(using=self._db)
        return user


class User(AbstractBaseUser, GroupScopedModel):
    entra_object_id = models.UUIDField(null=True, blank=True, help_text="Entra ID 'oid' claim")
    email = models.EmailField(  # stored lower-case (CHECK below)
        max_length=254, unique=True, null=True, blank=True, help_text="Empty without a mailbox of one's own"
    )
    sign_in_name = models.CharField(
        max_length=40, unique=True, null=True, blank=True, help_text="Employee ID, for sign-in by password"
    )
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
            models.CheckConstraint(
                condition=Q(sign_in_name__isnull=True)
                | Q(sign_in_name__regex=r"^[A-Z0-9][A-Z0-9._-]*$"),  # no "@": never mistaken for an e-mail
                name="user_sign_in_name_chk",
            ),
            models.CheckConstraint(
                condition=Q(email__isnull=False) | Q(sign_in_name__isnull=False), name="user_has_a_login"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.display_name} <{self.email or self.sign_in_name}>"


class SignInCredential(models.Model):
    """State of a person's password (the hash itself is ``user.password``). Technical: what happens is
    written to the audit log by name, not row by row."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, primary_key=True, related_name="credential", db_column="user_id"
    )
    must_change = models.BooleanField(default=True, help_text="A first password: choose another one")
    expires_at = models.DateTimeField(null=True, blank=True, help_text="End of a first password")
    password_set_at = models.DateTimeField(null=True, blank=True)
    failed_tries = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = schema_table("adm", "sign_in_credential")

    def __str__(self) -> str:
        return str(self.user_id)


class SignInSession(models.Model):
    """One sign-in with a password. The token itself is known to the person's browser only."""

    id = models.UUIDField(primary_key=True, default=new_id, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+", db_column="user_id")
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField()
    last_used_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    ip_address = models.CharField(max_length=64, blank=True, default="")
    user_agent = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = schema_table("adm", "sign_in_session")
        indexes = [
            models.Index(fields=["user"], condition=Q(ended_at__isnull=True), name="sign_in_session_open_ix")
        ]

    def __str__(self) -> str:
        return f"{self.user_id} {self.created_at:%Y-%m-%d %H:%M}"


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

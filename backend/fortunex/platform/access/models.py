"""Roles, permissions, data scope, delegation and business teams (schemas ``adm`` and ``core``).

Design: docs/modules/role-and-data-scope.md §4. Grants, extra scopes, delegations and team
memberships are never deleted: they are ended, with who, when and why, so it can always be shown
who could do what on a past day. The database enforces this (no DELETE policy for the API role) and
refuses overlapping periods.

Which customers a team serves is ``core.business_team_customer`` in the masters module, which knows
parties; this module may not depend on a business module.
"""

from __future__ import annotations

from datetime import date, timedelta
from enum import StrEnum

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q, Value
from django.db.models.functions import Coalesce

from fortunex.platform.access.domain.rules import (
    LIVE_STATUSES,
    MAX_DELEGATION_DAYS,
    MAX_REASON,
    ROLE_CODE_SQL,
    TEAM_CODE_SQL,
    ConflictSeverity,
    ExtraScopeAccess,
    ExtraScopeType,
    GrantStatus,
    ScopeType,
    TeamRole,
)
from fortunex.platform.tenancy.models import NIL_UUID
from fortunex.shared_kernel.application.authorization import PERMISSION_PATTERN
from fortunex.shared_kernel.application.permissions import PermissionKind, PermissionLevel
from fortunex.shared_kernel.infrastructure.models import BaseModel, GroupScopedModel, schema_table


def _choices(enum: type[StrEnum]) -> list[tuple[str, str]]:
    return [(m.value, m.value.replace("_", " ").capitalize()) for m in enum]


def _in(field: str, enum: type[StrEnum]) -> Q:
    return Q(**{f"{field}__in": [m.value for m in enum]})


def _period(since: str, until: str) -> Func:
    """Inclusive date range; an empty end is open."""
    return Func(F(since), F(until), Value("[]"), function="daterange", output_field=DateRangeField())


def _or_nil(field: str) -> Coalesce:
    """NULL ("all companies", "all roles") compared as one value of its own."""
    return Coalesce(field, Value(NIL_UUID, output_field=models.UUIDField()))


def _valid_range() -> Q:
    return Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from"))


def _user_fk(column: str, *, null: bool = False) -> models.ForeignKey:
    return models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=null,
        blank=null,
        related_name="+",
        db_column=column,
    )


def _company_fk() -> models.ForeignKey:
    return models.ForeignKey(
        "tenancy.Company",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_column="company_id",
        help_text="Empty = every company the person may enter",
    )


SCOPE_TYPE_CHOICES = _choices(ScopeType)
GRANT_STATUS_CHOICES = _choices(GrantStatus)
TEAM_ROLE_CHOICES = _choices(TeamRole)


class Ended(models.Model):
    """Who ended the row, when and why. All three are set together, or none."""

    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = _user_fk("revoked_by", null=True)
    revoke_reason = models.CharField(max_length=MAX_REASON, blank=True, default="")

    class Meta:
        abstract = True
        constraints = [
            # revoked_by stays empty when the owner command ended the row: no person signed in.
            models.CheckConstraint(
                condition=Q(revoked_at__isnull=True, revoked_by__isnull=True, revoke_reason="")
                | (Q(revoked_at__isnull=False) & ~Q(revoke_reason="")),
                name="%(app_label)s_%(class)s_revoked_chk",
            )
        ]


# --- what may be done ------------------------------------------------------------------------------
class Permission(BaseModel):
    """The catalogue declared in code, for every group. Written by ``sync_permissions`` only."""

    code = models.CharField(max_length=80, unique=True)
    module = models.CharField(max_length=40)
    label = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True, default="")
    kind = models.CharField(max_length=10, choices=_choices(PermissionKind))
    level = models.CharField(max_length=10, choices=_choices(PermissionLevel))
    is_sensitive = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = schema_table("adm", "permission")
        ordering = ("code",)
        constraints = [
            models.CheckConstraint(
                condition=Q(code__regex=PERMISSION_PATTERN.pattern), name="permission_code_chk"
            ),
            models.CheckConstraint(condition=_in("kind", PermissionKind), name="permission_kind_chk"),
            models.CheckConstraint(condition=_in("level", PermissionLevel), name="permission_level_chk"),
        ]

    def __str__(self) -> str:
        return self.code


class Role(GroupScopedModel):
    code = models.CharField(max_length=30, help_text="Used by approval policies, e.g. BUSINESS_HEAD")
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True, default="")
    is_system = models.BooleanField(default=False, help_text="A standard role: its code never changes")
    default_scope = models.CharField(max_length=15, choices=SCOPE_TYPE_CHOICES, default=ScopeType.NONE.value)
    needs_approval = models.BooleanField(default=False, help_text="Management approves each grant")
    is_active = models.BooleanField(default=True)
    permissions: models.ManyToManyField = models.ManyToManyField(
        Permission, through="RolePermission", related_name="roles"
    )

    class Meta:
        db_table = schema_table("adm", "role")
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=["group", "code"], name="role_group_code_uq"),
            models.CheckConstraint(condition=Q(code__regex=ROLE_CODE_SQL), name="role_code_chk"),
            models.CheckConstraint(condition=~Q(name=""), name="role_name_chk"),
            models.CheckConstraint(condition=_in("default_scope", ScopeType), name="role_scope_chk"),
        ]

    def __str__(self) -> str:
        return self.code


class RolePermission(GroupScopedModel):
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="role_permissions")
    permission = models.ForeignKey(Permission, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = schema_table("adm", "role_permission")
        constraints = [models.UniqueConstraint(fields=["role", "permission"], name="role_permission_uq")]


class RoleConflict(GroupScopedModel):
    """Separation of duties. A pair is stored once, the smaller id first."""

    role_a = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="+")
    role_b = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="+")
    severity = models.CharField(max_length=5, choices=_choices(ConflictSeverity))
    reason = models.CharField(max_length=MAX_REASON)

    class Meta:
        db_table = schema_table("adm", "role_conflict")
        constraints = [
            models.UniqueConstraint(fields=["role_a", "role_b"], name="role_conflict_pair_uq"),
            models.CheckConstraint(condition=Q(role_a__lt=F("role_b")), name="role_conflict_order_chk"),
            models.CheckConstraint(condition=_in("severity", ConflictSeverity), name="role_conflict_sev_chk"),
            models.CheckConstraint(condition=~Q(reason=""), name="role_conflict_reason_chk"),
        ]


# --- who holds it ----------------------------------------------------------------------------------
class UserRole(GroupScopedModel, Ended):
    """A role given to a person, for one company or for all they may enter."""

    user = _user_fk("user_id")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="grants")
    company = _company_fk()
    scope_type = models.CharField(  # noqa: DJ001 - NULL means "the role's default", '' would be a value
        max_length=15,
        choices=SCOPE_TYPE_CHOICES,
        null=True,
        blank=True,
        help_text="Empty = the role's default scope",
    )
    valid_from = models.DateField(default=date.today)
    valid_to = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=GRANT_STATUS_CHOICES, default=GrantStatus.ACTIVE.value)
    approval_request_id = models.UUIDField(null=True, blank=True)
    reason = models.CharField(max_length=MAX_REASON)

    class Meta(Ended.Meta):
        abstract = False
        db_table = schema_table("adm", "user_role")
        constraints = [
            *Ended.Meta.constraints,
            models.CheckConstraint(condition=_valid_range(), name="user_role_range_chk"),
            models.CheckConstraint(condition=_in("status", GrantStatus), name="user_role_status_chk"),
            models.CheckConstraint(
                condition=Q(scope_type__isnull=True) | _in("scope_type", ScopeType),
                name="user_role_scope_chk",
            ),
            models.CheckConstraint(condition=~Q(reason=""), name="user_role_reason_chk"),
            models.CheckConstraint(
                condition=Q(status=GrantStatus.REVOKED.value, revoked_at__isnull=False)
                | (~Q(status=GrantStatus.REVOKED.value) & Q(revoked_at__isnull=True)),
                name="user_role_revoked_status_chk",
            ),
            ExclusionConstraint(
                name="user_role_no_overlap",
                expressions=[
                    ("user", RangeOperators.EQUAL),
                    ("role", RangeOperators.EQUAL),
                    (_or_nil("company"), RangeOperators.EQUAL),
                    (_period("valid_from", "valid_to"), RangeOperators.OVERLAPS),
                ],
                condition=Q(status__in=sorted(s.value for s in LIVE_STATUSES)),
            ),
        ]
        indexes = [
            models.Index(
                fields=["user"], name="user_role_active_user_ix", condition=Q(status=GrantStatus.ACTIVE.value)
            ),
            models.Index(
                fields=["role", "company"],
                name="user_role_active_role_ix",
                condition=Q(status=GrantStatus.ACTIVE.value),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.role_id} held by {self.user_id}"


# --- business teams --------------------------------------------------------------------------------
class BusinessTeam(GroupScopedModel):
    """A buyer-focused merchandising team: the main profit and data-scope unit."""

    code = models.CharField(max_length=30)
    name = models.CharField(max_length=80)
    product_focus = models.CharField(max_length=100, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = schema_table("core", "business_team")
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=["group", "code"], name="business_team_code_uq"),
            models.CheckConstraint(condition=Q(code__regex=TEAM_CODE_SQL), name="business_team_code_chk"),
            models.CheckConstraint(condition=~Q(name=""), name="business_team_name_chk"),
        ]

    def __str__(self) -> str:
        return self.name


class BusinessTeamMember(GroupScopedModel):
    """Who works in the team, and when. Several heads are possible (Reema and Ravi)."""

    business_team = models.ForeignKey(BusinessTeam, on_delete=models.PROTECT, related_name="members")
    user = _user_fk("user_id")
    team_role = models.CharField(max_length=12, choices=TEAM_ROLE_CHOICES)
    valid_from = models.DateField(default=date.today)
    valid_to = models.DateField(null=True, blank=True)

    class Meta:
        db_table = schema_table("core", "business_team_member")
        constraints = [
            models.CheckConstraint(condition=_valid_range(), name="team_member_range_chk"),
            models.CheckConstraint(condition=_in("team_role", TeamRole), name="team_member_role_chk"),
            ExclusionConstraint(
                name="team_member_no_overlap",
                expressions=[
                    ("business_team", RangeOperators.EQUAL),
                    ("user", RangeOperators.EQUAL),
                    (_period("valid_from", "valid_to"), RangeOperators.OVERLAPS),
                ],
            ),
        ]


# --- beyond the role -------------------------------------------------------------------------------
class DataScope(GroupScopedModel, Ended):
    """An extra team or customer for one person. The normal scope comes from role and team."""

    user = _user_fk("user_id")
    company = _company_fk()
    scope_type = models.CharField(max_length=15, choices=_choices(ExtraScopeType))
    business_team = models.ForeignKey(
        BusinessTeam, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    party_id = models.UUIDField(null=True, blank=True, help_text="core.party; FK added by masters")
    access = models.CharField(
        max_length=4, choices=_choices(ExtraScopeAccess), default=ExtraScopeAccess.VIEW.value
    )
    valid_from = models.DateField(default=date.today)
    valid_to = models.DateField(null=True, blank=True)
    reason = models.CharField(max_length=MAX_REASON)

    class Meta(Ended.Meta):
        abstract = False
        db_table = schema_table("adm", "data_scope")
        constraints = [
            *Ended.Meta.constraints,
            models.CheckConstraint(condition=_valid_range(), name="data_scope_range_chk"),
            models.CheckConstraint(condition=_in("access", ExtraScopeAccess), name="data_scope_access_chk"),
            models.CheckConstraint(condition=~Q(reason=""), name="data_scope_reason_chk"),
            models.CheckConstraint(
                condition=Q(
                    scope_type=ExtraScopeType.BUSINESS_TEAM.value,
                    business_team__isnull=False,
                    party_id__isnull=True,
                )
                | Q(
                    scope_type=ExtraScopeType.CUSTOMER.value,
                    business_team__isnull=True,
                    party_id__isnull=False,
                ),
                name="data_scope_target_chk",
            ),
            ExclusionConstraint(
                name="data_scope_no_overlap",
                expressions=[
                    ("user", RangeOperators.EQUAL),
                    (_or_nil("company"), RangeOperators.EQUAL),
                    (_or_nil("business_team"), RangeOperators.EQUAL),
                    (_or_nil("party_id"), RangeOperators.EQUAL),
                    (_period("valid_from", "valid_to"), RangeOperators.OVERLAPS),
                ],
                condition=Q(revoked_at__isnull=True),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.scope_type} for {self.user_id}"


class Delegation(GroupScopedModel, Ended):
    """Someone stands in for an approver. Approvals only: no permissions and no wider data."""

    delegator = _user_fk("delegator_id")
    delegate = _user_fk("delegate_id")
    company = _company_fk()
    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Empty = every approver role of the delegator",
    )
    starts_on = models.DateField()
    ends_on = models.DateField()
    reason = models.CharField(max_length=MAX_REASON)

    class Meta(Ended.Meta):
        abstract = False
        db_table = schema_table("adm", "delegation")
        constraints = [
            *Ended.Meta.constraints,
            models.CheckConstraint(condition=~Q(delegator=F("delegate")), name="delegation_other_chk"),
            models.CheckConstraint(
                condition=Q(ends_on__gte=F("starts_on"))
                & Q(ends_on__lte=F("starts_on") + timedelta(days=MAX_DELEGATION_DAYS)),
                name="delegation_length_chk",
            ),
            models.CheckConstraint(condition=~Q(reason=""), name="delegation_reason_chk"),
            ExclusionConstraint(
                name="delegation_no_overlap",
                expressions=[
                    ("delegator", RangeOperators.EQUAL),
                    (_or_nil("role"), RangeOperators.EQUAL),
                    (_or_nil("company"), RangeOperators.EQUAL),
                    (_period("starts_on", "ends_on"), RangeOperators.OVERLAPS),
                ],
                condition=Q(revoked_at__isnull=True),
            ),
        ]
        indexes = [
            models.Index(
                fields=["delegator", "ends_on"],
                name="delegation_open_ix",
                condition=Q(revoked_at__isnull=True),
            )
        ]

    def __str__(self) -> str:
        return f"{self.delegate_id} for {self.delegator_id}, {self.starts_on} to {self.ends_on}"

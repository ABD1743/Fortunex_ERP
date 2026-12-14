"""Roles, scopes and teams in PostgreSQL: constraints, row security, seeds and owner commands."""

from __future__ import annotations

from datetime import date, timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from fortunex.modules.masters.models import BusinessTeamCustomer, Party
from fortunex.platform.access import seed, services
from fortunex.platform.access.models import (
    BusinessTeam,
    BusinessTeamMember,
    DataScope,
    Delegation,
    Permission,
    Role,
    RoleConflict,
    RolePermission,
    UserRole,
)
from fortunex.platform.access.services import RoleGrant
from fortunex.platform.audit.models import AuditLog
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.notifications.models import Notification
from fortunex.platform.tenancy.models import TenantGroup
from fortunex.shared_kernel.application import permissions as catalogue
from fortunex.shared_kernel.application.context import RequestContext, use_context

pytestmark = pytest.mark.postgres
WHY = "Integration test"


@pytest.fixture
def access(tenant):
    seed.sync_permissions()
    seed.seed_standard_access(tenant["group"].pk)
    return tenant


@pytest.fixture
def person(access):
    def make(key: str, *companies: str, **extra) -> User:
        user = User.objects.create_user(
            email=f"{key}@fortunex.example", display_name=key.title(), group=access["group"], **extra
        )
        for i, code in enumerate(companies or ("fx",)):
            UserCompanyAccess.objects.create(user=user, company=access[code], is_default=i == 0)
        return user

    return make


def give(access, user: User, role: str, **extra) -> UserRole:
    return services.grant_role(access["group"].pk, RoleGrant(user.pk, role, WHY, **extra)).grant


def run(command: str, *args: str) -> str:
    out = StringIO()
    call_command(command, *args, stdout=out)
    return out.getvalue()


# --- seeds -----------------------------------------------------------------------------------------
def test_seeds_create_the_standard_set_once(access):
    group = access["group"].pk
    assert Role.objects.filter(group_id=group, is_system=True).count() == 19
    assert BusinessTeam.objects.filter(group_id=group).count() == 7
    assert Permission.objects.filter(is_active=True).count() == len(catalogue.declared_permissions())
    merchant = Role.objects.get(group_id=group, code="MERCHANT")
    assert set(merchant.permissions.values_list("code", flat=True)) == {
        "ai.review_buyer_po",
        "ai.review_sales_order_excel",
        "ai.run_extraction",
        "ai.view_drafts",
        "documents.upload",
        "documents.view",
        "masters.edit_parties",
    }
    before = (RolePermission.objects.count(), RoleConflict.objects.count(), AuditLog.objects.count())
    assert seed.sync_permissions() == seed.SyncResult()
    assert seed.seed_standard_access(group) == seed.SeedResult()
    assert (RolePermission.objects.count(), RoleConflict.objects.count(), AuditLog.objects.count()) == before


def test_a_release_never_gives_back_what_an_administrator_removed(access, monkeypatch):
    RolePermission.objects.get(role__code="MERCHANT", permission__code="masters.edit_parties").delete()
    entries = catalogue.declared_permissions()
    new = catalogue.PermissionDef(
        "masters.test_new",
        "New",
        "",
        catalogue.PermissionKind.WORK,
        catalogue.PermissionLevel.COMPANY,
        False,
        frozenset({"MERCHANT"}),
    )
    retired = entries.pop("rules.manage_settings")
    monkeypatch.setattr(seed, "declared_permissions", lambda: {**entries, new.code: new})
    result = seed.sync_permissions()
    assert result.added == (new.code,)
    assert result.retired == (retired.code,)
    assert result.granted == 2  # the merchant, and the role that holds everything
    codes = set(Role.objects.get(code="MERCHANT").permissions.values_list("code", flat=True))
    assert new.code in codes
    assert Role.objects.get(code="FULL_ACCESS").permissions.filter(code=new.code).exists()
    assert "masters.edit_parties" not in codes
    assert not Permission.objects.get(code=retired.code).is_active


# --- giving and ending roles -----------------------------------------------------------------------
def test_a_role_can_be_given_per_company_and_is_audited(access, person):
    user = person("rani.merchant", "fx", "ig")
    row = give(access, user, "MERCHANT", company_id=access["fx"].pk)
    give(access, user, "MERCHANT", company_id=access["ig"].pk)  # another company is another grant
    assert row.valid_from == timezone.localdate()
    entry = AuditLog.objects.get(entity_type="access.userrole", entity_id=str(row.pk))
    assert entry.action == "CREATE"
    assert entry.company_id == access["fx"].pk


def test_the_same_role_twice_in_one_period_is_refused(access, person):
    user = person("twice")
    first = give(access, user, "MERCHANT")
    with pytest.raises(services.GrantOverlaps):
        give(access, user, "MERCHANT")
    services.revoke_role(access["group"].pk, first.pk, WHY)
    give(access, user, "MERCHANT")  # possible again, and the history stays
    assert UserRole.objects.filter(user=user).count() == 2


@pytest.mark.parametrize(
    ("first", "second"),
    [("INTERNAL_AUDIT", "MERCHANT"), ("MANAGEMENT", "ACCOUNTS_HEAD"), ("SYSTEM_ADMIN", "BUSINESS_HEAD")],
)
def test_conflicting_roles_are_refused(access, person, first, second):
    user = person("both")
    give(access, user, first)
    with pytest.raises(services.RoleConflictFound) as caught:
        give(access, user, second, company_id=access["fx"].pk)
    assert first in caught.value.details["role"][0]


def test_a_warning_is_returned_but_does_not_stop(access, person):
    user = person("both")
    give(access, user, "COMMERCIAL_HEAD")
    result = services.grant_role(access["group"].pk, RoleGrant(user.pk, "MANAGEMENT", WHY))
    assert [w.other("MANAGEMENT") for w in result.warnings] == ["COMMERCIAL_HEAD"]


def test_who_may_not_receive_a_role(access, person):
    group = access["group"].pk
    with pytest.raises(services.ServiceAccountRole):
        give(access, person("robot", is_service_account=True), "MANAGEMENT")
    with pytest.raises(services.BusinessRuleViolation, match="disabled"):
        give(access, person("gone", is_active=False), "MERCHANT")
    with pytest.raises(services.ValidationFailed) as caught:
        give(access, person("fx.only"), "MERCHANT", company_id=access["ig"].pk)
    assert "company" in caught.value.details
    me = person("me")
    ctx = RequestContext(correlation_id="t", user_id=me.pk, group_id=group)
    with use_context(ctx), pytest.raises(services.SelfAccessChange):
        give(access, me, "SYSTEM_ADMIN")
    other = TenantGroup.objects.create(code="OTHER", name="Other group")
    with pytest.raises(services.NotFound):
        services.grant_role(other.pk, RoleGrant(me.pk, "MERCHANT", WHY))


def test_the_last_administrator_stays(access, person):
    group = access["group"].pk
    first = give(access, person("admin.one"), "SYSTEM_ADMIN")
    give(access, person("admin.temp"), "SYSTEM_ADMIN", valid_to=timezone.localdate() + timedelta(days=30))
    with pytest.raises(services.LastAdministrator):
        services.revoke_role(group, first.pk, WHY)
    second = give(access, person("admin.two"), "SYSTEM_ADMIN")
    services.revoke_role(group, first.pk, WHY)
    User.objects.filter(email="admin.one@fortunex.example").update(is_active=False)
    with pytest.raises(services.LastAdministrator):
        services.revoke_role(group, second.pk, WHY)


# --- owner commands --------------------------------------------------------------------------------
def test_first_administrator_and_management_on_a_fresh_system(access, person):
    person("it.admin")
    person("director")
    assert "SYSTEM_ADMIN given" in run(
        "grant_role", "--email", "IT.Admin@fortunex.example", "--role", "system_admin", "--reason", WHY
    )
    run("grant_role", "--email", "director@fortunex.example", "--role", "MANAGEMENT", "--reason", WHY)
    assert AuditLog.objects.filter(action="ROLE_BOOTSTRAP").count() == 2
    assert Notification.objects.count() == 0


def test_later_grants_need_break_glass_and_everyone_is_told(access, person):
    for key, role in (("it.admin", "SYSTEM_ADMIN"), ("director", "MANAGEMENT")):
        person(key)
        run("grant_role", "--email", f"{key}@fortunex.example", "--role", role, "--reason", WHY)
    person("second")
    args = ("--email", "second@fortunex.example", "--role", "SYSTEM_ADMIN", "--reason", WHY)
    with pytest.raises(CommandError, match="--break-glass"):
        run("grant_role", *args)
    run("grant_role", *args, "--break-glass")
    assert AuditLog.objects.filter(action="ROLE_BREAK_GLASS").count() == 1
    assert Notification.objects.filter(type_code="access.emergency_grant").count() == 3
    run("revoke_role", *args)
    assert Notification.objects.filter(title__contains="ended").count() == 2
    with pytest.raises(CommandError, match="does not hold"):
        run("revoke_role", *args)


def test_commands_explain_what_is_wrong(access, person):
    with pytest.raises(CommandError, match="provision_user"):
        run("grant_role", "--email", "nobody@fortunex.example", "--role", "SYSTEM_ADMIN", "--reason", WHY)
    person("it.admin")
    with pytest.raises(CommandError, match="reason"):
        run("grant_role", "--email", "it.admin@fortunex.example", "--role", "SYSTEM_ADMIN", "--reason", "x")


# --- what the database itself refuses --------------------------------------------------------------
def refused(constraint: str, make) -> None:
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        make()


def test_teams_scopes_and_delegations_are_guarded_by_constraints(access, person):
    g, a, b = access["group"], person("a"), person("b")
    rani, amit = BusinessTeam.objects.get(code="RANI"), BusinessTeam.objects.get(code="AMIT")
    day = date(2026, 12, 1)

    def member(team=rani, **kw):
        return BusinessTeamMember.objects.create(
            group=g, business_team=team, user=a, team_role="MERCHANT", **{"valid_from": day, **kw}
        )

    member(valid_to=date(2026, 12, 31))
    member(team=amit)
    member(valid_from=date(2027, 1, 1))
    refused("team_member_no_overlap", lambda: member(valid_from=date(2026, 12, 31)))
    refused("team_member_range_chk", lambda: member(valid_from=day, valid_to=date(2026, 11, 1)))

    def scope(**kw):
        values = {"scope_type": "BUSINESS_TEAM", "business_team": amit, "reason": WHY, **kw}
        return DataScope.objects.create(group=g, user=a, **values)

    scope()
    refused("data_scope_no_overlap", scope)
    refused("data_scope_target_chk", lambda: scope(scope_type="CUSTOMER"))
    refused("data_scope_target_chk", lambda: scope(business_team=None))

    def stand_in(**kw):
        values = {"delegator": a, "delegate": b, "starts_on": day, "ends_on": day + timedelta(days=60)}
        return Delegation.objects.create(group=g, reason=WHY, **{**values, **kw})

    refused("delegation_length_chk", lambda: stand_in(ends_on=day + timedelta(days=61)))
    refused("delegation_other_chk", lambda: stand_in(delegate=a))
    stand_in()
    refused("delegation_no_overlap", stand_in)


def test_the_party_of_a_customer_scope_must_exist(access, person):
    user = person("a")
    refused(
        "data_scope_party_fk",
        lambda: DataScope.objects.create(
            group=access["group"], user=user, scope_type="CUSTOMER", party_id=access["fx"].pk, reason=WHY
        ),
    )


def test_one_buyer_can_have_several_teams_but_each_once(access):
    party = Party.objects.create(
        group=access["group"], code="WMT", name="Walmart", name_key="walmart", country_id="US"
    )
    teams = BusinessTeam.objects.filter(code__in=["VANDANA", "AMIT", "RANI"])
    for team in teams:
        BusinessTeamCustomer.objects.create(group=access["group"], business_team=team, party=party)
    refused(
        "business_team_customer_uq",
        lambda: BusinessTeamCustomer.objects.create(
            group=access["group"], business_team=teams[0], party=party
        ),
    )


# --- row-level security ----------------------------------------------------------------------------
def test_api_role_sees_its_group_only_and_cannot_delete_history(access, person, as_app_role):
    row = give(access, person("a"), "MERCHANT")
    other = TenantGroup.objects.create(code="OTHER", name="Other group")
    seed.seed_standard_access(other.pk)
    with as_app_role(RequestContext(correlation_id="t", group_id=access["group"].pk)):
        assert Role.objects.count() == 19  # not 38
        assert UserRole.objects.count() == 1
        with connection.cursor() as c:
            c.execute("DELETE FROM adm.user_role WHERE id = %s", [row.pk])
            assert c.rowcount == 0
        with pytest.raises(DatabaseError), transaction.atomic():
            BusinessTeam.objects.create(group=other, code="SPY", name="Spy")
        assert Permission.objects.count() == len(catalogue.declared_permissions())
        with pytest.raises(DatabaseError), transaction.atomic():
            Permission.objects.create(code="x.y", module="x", label="x", kind="VIEW", level="GROUP")
    with as_app_role(None):
        assert Role.objects.count() == 0
        assert UserRole.objects.count() == 0


def test_manual_sql_is_written_to_the_audit_trail(access, person):
    row = give(access, person("a"), "MERCHANT")
    held = RolePermission.objects.filter(role_id=row.role_id).count()
    direct = AuditLog.objects.filter(action="DIRECT_SQL_CHANGE")
    assert direct.count() == 0  # the application's own changes are audited by the application
    with connection.cursor() as c:
        c.execute("SET LOCAL application_name = 'psql'")
        c.execute("UPDATE adm.user_role SET valid_to = '2099-01-01' WHERE id = %s", [row.pk])
        c.execute("DELETE FROM adm.role_permission WHERE role_id = %s", [row.role_id])
        c.execute("SET LOCAL application_name = 'fortunex-api'")
    entry = direct.get(entity_type="access.userrole")
    assert entry.entity_id == str(row.pk)
    assert entry.channel == "sql"
    assert entry.changes["application"] == "psql"
    assert entry.changes["before"]["valid_to"] is None
    assert entry.changes["after"]["valid_to"] == "2099-01-01"
    assert direct.filter(entity_type="access.rolepermission").count() == held > 0
    with connection.cursor() as c:  # the hash chain accepts these rows
        c.execute("SELECT audit.seal(5000)")
        c.execute("SELECT audit.verify_chain(%s)", [f"group:{access['group'].pk}"])
        assert c.fetchone()[0] is None

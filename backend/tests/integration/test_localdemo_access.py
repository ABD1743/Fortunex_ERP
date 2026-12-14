"""Permissions and approval roles of the local demo, and its database role."""

from __future__ import annotations

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from fortunex.platform.access import seed
from fortunex.platform.access.directory import AccessApproverDirectory
from fortunex.platform.access.models import BusinessTeam, UserRole
from fortunex.platform.approvals.domain.rules import ApproverScope
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.shared_kernel.application.authorization import has_permission, record_scope
from fortunex.shared_kernel.application.context import RequestContext
from localdemo.management.commands.prepare_local_demo import Command
from localdemo.people import PEOPLE

pytestmark = pytest.mark.postgres


@pytest.fixture
def demo_users(tenant):
    users = {}
    for p in PEOPLE:
        users[p.key] = User.objects.create_user(email=p.email, display_name=p.name, group=tenant["group"])
        company = tenant["ig"] if p.companies[0] == "IG" else tenant["fx"]
        UserCompanyAccess.objects.create(user=users[p.key], company=company, is_default=True)
    return users


@pytest.fixture
def bootstrapped(tenant):
    seed.sync_permissions()
    seed.seed_standard_access(tenant["group"].pk)


def test_people_get_their_real_role_and_team_once(tenant, demo_users, bootstrapped):
    prepare = Command()
    for _ in range(2):  # the demo is prepared again at every start
        for person in PEOPLE:
            prepare._access(person)
    assert UserRole.objects.count() == len(PEOPLE)
    fx = tenant["fx"].pk

    def ctx(key: str) -> RequestContext:
        user = demo_users[key]
        return RequestContext(correlation_id="t", user_id=user.pk, group_id=user.group_id, company_ids=(fx,))

    rani = BusinessTeam.objects.get(code="RANI").pk
    scope = record_scope(ctx("merchandiser"), "ai.review_buyer_po", company_id=fx)
    assert scope.teams == {rani}
    assert not has_permission(ctx("merchandiser"), "ai.manage_automation", company_id=fx)
    assert record_scope(ctx("management"), "ai.view_drafts", company_id=fx).everything
    # Administrators give access; they see no business data themselves.
    assert has_permission(ctx("it.admin"), "approvals.manage_policies")
    assert record_scope(ctx("it.admin"), "ai.view_drafts", company_id=fx).is_empty


def test_approvers_are_the_people_with_the_role(tenant, demo_users, bootstrapped):
    for person in PEOPLE:
        Command._access(person)
    found = AccessApproverDirectory().users_with_roles(
        group_id=tenant["group"].pk,
        company_id=tenant["fx"].pk,
        roles=("COMMERCIAL_HEAD",),
        scope=ApproverScope.GROUP,
        attributes={},
    )
    assert found == {demo_users["commercial.head"].pk}


def test_a_second_api_role_is_as_limited_as_the_first(db, monkeypatch, capsys):
    monkeypatch.setenv("SECOND_ROLE", "x" * 32)
    with pytest.raises(CommandError, match="--role must look like"):
        call_command("bootstrap_db_roles", role='fx_a"; DROP ROLE x', password_env="SECOND_ROLE")
    call_command("bootstrap_db_roles", role="fx_second_test", password_env="SECOND_ROLE")
    with connection.cursor() as c:  # rolled back with the test
        c.execute(
            "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = %s",
            ["fx_second_test"],
        )
        assert c.fetchone() == (False, False, False, False)
        c.execute("SELECT has_table_privilege('fx_second_test', 'audit.audit_log', 'UPDATE')")
        assert c.fetchone() == (False,)
    assert "x" * 32 not in capsys.readouterr().out

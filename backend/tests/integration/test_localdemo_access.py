"""Permissions and approval roles of the local demo, and its database role."""

from __future__ import annotations

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from fortunex.platform.approvals.domain.rules import ApproverScope
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.shared_kernel.application.context import RequestContext
from localdemo.access import DemoApproverDirectory, DemoPermissionChecker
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


def test_permissions_hold_for_the_person_and_their_company_only(tenant, demo_users):
    checker = DemoPermissionChecker()
    fx, ig = tenant["fx"].pk, tenant["ig"].pk

    def ctx(user: User) -> RequestContext:
        return RequestContext(correlation_id="t", user_id=user.pk, group_id=user.group_id, company_ids=(fx,))

    merchandiser = ctx(demo_users["merchandiser"])
    assert checker.has_permission(merchandiser, "ai.review_drafts", company_id=fx)
    assert not checker.has_permission(merchandiser, "ai.review_drafts", company_id=ig)
    assert not checker.has_permission(merchandiser, "ai.manage_automation")
    assert not checker.has_permission(ctx(tenant["user"]), "ai.review_drafts")  # not a demo person
    assert not checker.has_permission(RequestContext(correlation_id="t"), "ai.review_drafts")
    User.objects.filter(pk=demo_users["merchandiser"].pk).update(is_active=False)
    assert not checker.has_permission(merchandiser, "ai.review_drafts")


def test_approvers_are_the_people_with_the_role(tenant, demo_users):
    found = DemoApproverDirectory().users_with_roles(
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

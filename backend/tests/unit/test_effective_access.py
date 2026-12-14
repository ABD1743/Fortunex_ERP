"""What one person may do: roles, teams and extra scopes joined (role-and-data-scope.md §6.1)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.apps import apps

from fortunex.docintel.schemas import SCHEMA_FOR_TYPE
from fortunex.platform.access.domain.effective import ExtraScope, HeldRole, PersonAccess
from fortunex.platform.access.domain.rules import ExtraScopeAccess, ScopeType
from fortunex.platform.access.domain.standard import ROLES
from fortunex.platform.ai.permissions import REVIEW_PERMISSIONS
from fortunex.platform.documents.permissions import EVERY_WORKING_ROLE
from fortunex.shared_kernel.application.authorization import NO_RECORDS, RecordScope
from fortunex.shared_kernel.application.permissions import PermissionKind
from fortunex.shared_kernel.infrastructure.scoping import ScopeColumns, scope_columns_of

FX, IG, RANI, AMIT, WALMART = (uuid4() for _ in range(5))
P = "ai.view_drafts"
VIEW, WORK = PermissionKind.VIEW, PermissionKind.WORK


def role(scope: ScopeType, company=None, code="R", permissions=(P,)) -> HeldRole:
    return HeldRole(code, code, company, scope, frozenset(permissions))


MERCHANT = role(ScopeType.BUSINESS_TEAM)
LOOK = ExtraScope(FX, ExtraScopeAccess.VIEW, team_id=AMIT)
PORTAL = ExtraScope(None, ExtraScopeAccess.WORK, customers=frozenset({WALMART}))


@pytest.mark.parametrize(
    ("person", "kind", "company", "expected"),
    [
        (PersonAccess(), VIEW, FX, NO_RECORDS),
        # teams and extra scopes give nothing without a role that holds the permission
        (PersonAccess((), frozenset({RANI}), (LOOK,)), VIEW, FX, NO_RECORDS),
        (PersonAccess((role(ScopeType.ALL, permissions=()),)), VIEW, FX, NO_RECORDS),
        (PersonAccess((role(ScopeType.ALL),)), VIEW, FX, RecordScope(everything=True)),
        (PersonAccess((role(ScopeType.ALL, IG),)), VIEW, FX, NO_RECORDS),
        (
            PersonAccess((MERCHANT,), frozenset({RANI})),
            WORK,
            FX,
            RecordScope(teams=frozenset({RANI}), own_unassigned=True),
        ),
        # an extra scope to look counts for looking, in its own company
        (
            PersonAccess((MERCHANT,), frozenset({RANI}), (LOOK,)),
            VIEW,
            FX,
            RecordScope(teams=frozenset({RANI, AMIT}), own_unassigned=True),
        ),
        (
            PersonAccess((MERCHANT,), frozenset({RANI}), (LOOK,)),
            WORK,
            FX,
            RecordScope(teams=frozenset({RANI}), own_unassigned=True),
        ),
        (
            PersonAccess((MERCHANT,), frozenset({RANI}), (LOOK,)),
            VIEW,
            IG,
            RecordScope(teams=frozenset({RANI}), own_unassigned=True),
        ),
        # a role without records of its own works on its customers only
        (
            PersonAccess((role(ScopeType.NONE),), frozenset({RANI}), (PORTAL,)),
            WORK,
            FX,
            RecordScope(customers=frozenset({WALMART})),
        ),
        (PersonAccess((role(ScopeType.OWN_RECORDS),), frozenset({RANI})), VIEW, FX, RecordScope(own=True)),
        # two roles: the wider one wins
        (
            PersonAccess((MERCHANT, role(ScopeType.ALL, FX)), frozenset({RANI})),
            VIEW,
            FX,
            RecordScope(everything=True),
        ),
    ],
)
def test_scope_is_the_union_of_what_the_person_holds(person, kind, company, expected):
    assert person.records(P, kind, company) == expected


def test_data_of_all_companies_needs_a_grant_for_all_companies():
    assert PersonAccess((role(ScopeType.ALL),)).holds_everywhere(P)
    assert not PersonAccess((role(ScopeType.ALL, FX), role(ScopeType.ALL, IG))).holds_everywhere(P)


def test_every_record_with_a_team_says_how_it_is_limited():
    """A new model with a team must declare its columns, or ``scoped()`` cannot protect it."""
    own_tables = {"access"}  # who is in a team is administration, not a business record
    found = 0
    for model in apps.get_models():
        if model._meta.app_label in own_tables or model._meta.label == "masters.BusinessTeamCustomer":
            continue
        if any(f.name == "business_team" for f in model._meta.get_fields()):
            assert isinstance(scope_columns_of(model), ScopeColumns), model
            found += 1
    assert found >= 2


def test_every_type_ai_can_read_has_a_reviewer():
    assert set(SCHEMA_FOR_TYPE) == set(REVIEW_PERMISSIONS)


def test_the_working_roles_are_all_but_the_viewer():
    assert set(EVERY_WORKING_ROLE) == {r.code for r in ROLES} - {
        "VIEWER",
        "FULL_ACCESS",
    }  # it gets everything in the seed

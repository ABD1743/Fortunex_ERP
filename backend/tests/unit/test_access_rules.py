"""Rules of roles and data scope that need no database, and the permission catalogue."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest

from fortunex.platform.access.domain.rules import (
    ROLE_CODE_SQL,
    Conflict,
    ConflictSeverity,
    Grant,
    Period,
    conflicts_of,
    is_lasting_administrator,
)
from fortunex.platform.access.domain.standard import CONFLICTS, ROLES, TEAMS
from fortunex.platform.ai.permissions import REVIEW_PERMISSIONS
from fortunex.platform.approvals.management.commands.seed_approval_policies import POLICIES
from fortunex.shared_kernel.application import permissions
from fortunex.shared_kernel.infrastructure.rls import group_rls_no_delete

FX, IG = uuid4(), uuid4()
D = date
OPEN = Period(D(2026, 12, 1))
CODE = Path(permissions.__file__).resolve().parents[2]  # the fortunex package


@pytest.mark.parametrize(
    ("a", "b", "meets"),
    [
        (Period(D(2026, 1, 1), D(2026, 1, 31)), Period(D(2026, 1, 31)), True),  # the last day counts
        (Period(D(2026, 1, 1), D(2026, 1, 31)), Period(D(2026, 2, 1)), False),
        (Period(D(2026, 1, 1)), Period(D(2030, 1, 1)), True),
        (Period(D(2026, 5, 1), D(2026, 5, 1)), Period(D(2026, 5, 1), D(2026, 5, 1)), True),
    ],
)
def test_periods_overlap_on_inclusive_dates(a, b, meets):
    assert a.overlaps(b) is meets
    assert b.overlaps(a) is meets


def test_conflicts_need_the_same_company_and_time():
    rule = Conflict("INTERNAL_AUDIT", "MERCHANT", ConflictSeverity.BLOCK, "x")
    wanted = Grant("MERCHANT", FX, OPEN)
    assert conflicts_of(wanted, [Grant("INTERNAL_AUDIT", None, OPEN)], [rule]) == [rule]  # all companies
    assert conflicts_of(wanted, [Grant("INTERNAL_AUDIT", IG, OPEN)], [rule]) == []
    ended = Grant("INTERNAL_AUDIT", FX, Period(D(2026, 1, 1), D(2026, 11, 30)))
    assert conflicts_of(wanted, [ended], [rule]) == []
    assert conflicts_of(Grant("QA", FX, OPEN), [Grant("INTERNAL_AUDIT", FX, OPEN)], [rule]) == []


def test_blocking_conflicts_come_first():
    warn = Conflict("A_ROLE", "MERCHANT", ConflictSeverity.WARN, "w")
    block = Conflict("MERCHANT", "Z_ROLE", ConflictSeverity.BLOCK, "b")
    held = [Grant("A_ROLE", None, OPEN), Grant("Z_ROLE", None, OPEN)]
    assert conflicts_of(Grant("MERCHANT", FX, OPEN), held, [warn, block]) == [block, warn]


def test_a_lasting_administrator_has_every_company_and_no_end():
    today = D(2026, 12, 13)
    assert is_lasting_administrator(Grant("SYSTEM_ADMIN", None, OPEN), today)
    assert not is_lasting_administrator(Grant("SYSTEM_ADMIN", FX, OPEN), today)
    assert not is_lasting_administrator(Grant("SYSTEM_ADMIN", None, Period(OPEN.since, D(2027, 1, 1))), today)
    assert not is_lasting_administrator(Grant("SYSTEM_ADMIN", None, Period(D(2027, 1, 1))), today)


def test_standard_roles_cover_every_approval_policy():
    codes = [r.code for r in ROLES]
    assert len(codes) == len(set(codes)) == 19
    assert all(re.match(ROLE_CODE_SQL, c) for c in codes)
    named = {
        role
        for _, _, _, steps, _ in POLICIES
        for step in steps
        for role in (*step.approver_roles, *step.escalate_to_roles)
    }
    assert named <= set(codes)
    # Whoever approves something gets the role only after an approval.
    assert {r.code for r in ROLES if r.needs_approval} == named | {"SYSTEM_ADMIN", "FULL_ACCESS"}
    assert "FULL_ACCESS" not in named  # it does everything except approving for others


def test_standard_conflicts_name_known_roles_once():
    codes = {r.code for r in ROLES}
    pairs = [frozenset((c.role_a, c.role_b)) for c in CONFLICTS]
    assert all(len(p) == 2 and p <= codes for p in pairs)
    assert len(pairs) == len(set(pairs))
    assert len(TEAMS) == len({t.code for t in TEAMS}) == 7


def test_catalogue_defaults_name_known_roles():
    codes = {r.code for r in ROLES}
    declared = permissions.declared_permissions()
    assert declared, "no module declared a permission"
    for entry in declared.values():
        assert entry.default_roles <= codes, entry.code
        assert entry.default_roles, f"{entry.code} is given to nobody"


def test_every_declared_permission_is_checked_and_every_check_is_declared():
    """The role screen must never offer a switch that does nothing, nor the code ask for an unknown one."""
    declared = {e.code for e in permissions.declared_permissions().values()}
    constants, sources = {}, []
    for path in CODE.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if path.name == "permissions.py" and path.parent.name != "application" and path.parent.name != "api":
            constants.update(re.findall(r'^([A-Z_]+) = declare\(\s*"([^"]+)"', text, re.M))
        else:
            sources.append(text)
            literal = re.findall(r'(?:requires_permission|has_permission)\([^)"]*"([a-z_]+\.[a-z_]+)"', text)
            # examples in docstrings of the shared kernel aside, codes are used through constants
            assert path.parts[-3:-1] == ("shared_kernel", "application") or not literal, (path, literal)
    assert set(constants.values()) == declared
    checks = "has_permission|record_scope|scoped|scope_filter|in_scope"
    by_document_type = set(REVIEW_PERMISSIONS.values())  # looked up by the type of the draft
    for name, code in constants.items():
        module = code.partition(".")[0]
        assert (
            any(
                re.search(rf"(?:requires_permission\({name}\b|(?:{checks})\(.{{0,150}}?\b{name}\b)", s, re.S)
                for s in sources
            )
            or code in by_document_type
        ), f"{module}: {name} is declared but never checked"


def test_declaring_twice_with_other_settings_is_refused():
    with pytest.raises(ValueError, match="declared twice"):
        permissions.declare("ai.review_buyer_po", "Something else")
    with pytest.raises(ValueError, match="Invalid permission code"):
        permissions.declare("mer.order.approve", "Two dots")


def test_history_tables_have_no_delete_policy():
    sql = group_rls_no_delete("adm", "user_role")
    assert "FOR SELECT" in sql
    assert "FOR UPDATE" in sql
    assert "DELETE" not in sql.replace("FORCE", "")

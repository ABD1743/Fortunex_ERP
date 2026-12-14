"""Approvers found by role, team and stand-in, with the ERP's own directory and seeded policies."""

from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone

from fortunex.platform.access import delegations
from fortunex.platform.access.delegations import NewDelegation, create_delegation, end_delegation
from fortunex.platform.access.domain.standard import ROLES
from fortunex.platform.access.models import BusinessTeamMember, Delegation, UserRole
from fortunex.platform.access.services import (
    RoleConflictFound,
    RoleGrant,
    SelfAccessChange,
    give_role,
    grant_role,
    revoke_role,
)
from fortunex.platform.approvals import selectors, services
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.approvals.management.commands.seed_approval_policies import POLICIES
from fortunex.platform.approvals.models import ApprovalPolicy, ApprovalRequest
from fortunex.platform.identity.models import UserCompanyAccess
from fortunex.platform.notifications.models import Notification
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    BusinessRuleViolation,
    InvalidStateTransition,
    ValidationFailed,
)
from tests.integration.approvals_support import decide, submit
from tests.integration.scope_support import World, world
from tests.integration.test_documents import store, types

__all__ = ["store", "types", "world"]
pytestmark = pytest.mark.postgres
JOB = RequestContext(correlation_id="job", channel="job")


@pytest.fixture
def office(world: World, dhaka, handler) -> World:
    """The world of two teams with its SOP policies, Management and Internal Audit."""
    call_command("seed_approval_policies", verbosity=0)
    world.person("director", "MANAGEMENT")
    world.person("auditor", "INTERNAL_AUDIT")
    return world


def today() -> date:
    return timezone.localdate()


def names(request: ApprovalRequest, step_no: int = 1) -> dict[str, str]:
    rows = request.steps.get(step_no=step_no).approvers.filter(removed_at__isnull=True)
    return {r.user.email.partition("@")[0]: r.source for r in rows.select_related("user")}


def order_of(office: World, team: str | None = "RANI", by: str = "rani", doc_type: str = "SALE_ORDER"):
    attributes = {"business_team_id": str(office.team(team).pk)} if team else {}
    return submit(office.tenant, office.people[by], doc_type, f"SO-{uuid4().hex[:6]}", **attributes)


def end_role(office: World, who: str, reason: str = "Left the team") -> None:
    grant = UserRole.objects.get(user=office.people[who], status="ACTIVE")
    with office.as_("admin"):
        revoke_role(office.tenant["group"].pk, grant.pk, reason)


def stand_in(office: World, approver: str, delegate: str, *, by: str | None = None, **kwargs) -> Delegation:
    values = {"starts_on": today(), "ends_on": today() + timedelta(days=5), "reason": "Annual leave"}
    with office.as_(by or approver):
        return create_delegation(
            NewDelegation(
                delegate_id=office.people[delegate].pk,
                delegator_id=office.people[approver].pk if by else None,
                **{**values, **kwargs},
            )
        )


# --- who approves -----------------------------------------------------------------------------------
def test_every_seeded_policy_finds_its_approvers(office):
    """Done when: all seeded policies find approvers (design §14, step 3)."""
    office.person("accounts", "ACCOUNTS_HEAD")
    expected = {
        "BUSINESS_HEAD": "rani.head",
        "MANAGEMENT": "director",
        "INTERNAL_AUDIT": "auditor",
        "COMMERCIAL_HEAD": "commercial",
        "ACCOUNTS_HEAD": "accounts",
    }
    for code, _, doc_type, steps, _ in POLICIES:
        request = order_of(office, doc_type=doc_type)
        assert request.policy_code == code
        for step in steps:
            wanted = {expected[r] for r in step.approver_roles if r in expected}
            assert set(names(request, step.step_no)) == wanted, (code, step.name)
            request = decide(office.tenant, office.people[wanted.copy().pop()], request)
        request.refresh_from_db()
        assert request.status == "APPROVED", code


def test_the_business_head_of_the_team_approves_not_another(office):
    request = order_of(office, "AMIT", by="amit")
    assert names(request) == {"amit.head": "ASSIGNED"}
    with pytest.raises(services.NotAnApprover):
        decide(office.tenant, office.people["rani.head"], request)
    with pytest.raises(services.NoEligibleApprover):
        order_of(office, None)  # no team: nobody is guessed


@pytest.mark.parametrize("change", ["other_company", "future", "over", "left_team", "inactive", "no_company"])
def test_a_role_counts_only_where_and_while_it_is_held(office, change):
    head = office.people["rani.head"]
    grants = UserRole.objects.filter(user=head)
    yesterday, tomorrow = today() - timedelta(days=1), today() + timedelta(days=1)
    if change == "other_company":
        grants.update(company=office.tenant["ig"])
    elif change == "future":
        grants.update(valid_from=tomorrow)
    elif change == "over":
        grants.update(valid_from=yesterday, valid_to=yesterday)
    elif change == "left_team":
        BusinessTeamMember.objects.filter(user=head).update(valid_from=yesterday, valid_to=yesterday)
    elif change == "inactive":
        type(head).objects.filter(pk=head.pk).update(is_active=False)
    else:
        UserCompanyAccess.objects.filter(user=head).delete()
    with pytest.raises(services.NoEligibleApprover):
        order_of(office)


def test_approvers_are_found_with_the_restricted_database_login(office, as_app_role):
    with as_app_role(office.ctx("rani")):
        request = services.submit(
            services.SubmitApproval(
                doc_type="SALE_ORDER",
                subject_type="test.document",
                subject_id=uuid4(),
                subject_ref="SO-1",
                company_id=office.tenant["fx"].pk,
                attributes={"business_team_id": str(office.team("RANI").pk)},
            )
        )
    assert names(request) == {"rani.head": "ASSIGNED"}
    with as_app_role(office.ctx("rani.head")):
        services.decide(request.pk, Decision.APPROVE, expected_version=request.row_version)


# --- access changes while a request waits --------------------------------------------------------------
def test_a_revoked_role_cannot_approve_what_already_waits(office):
    """Done when: the revoked-role test passes (design §14, step 3)."""
    office.person("rani.manager", "MERCH_MANAGER", "RANI")
    request = order_of(office)
    assert names(request) == {"rani.head": "ASSIGNED", "rani.manager": "ASSIGNED"}

    end_role(office, "rani.head")
    assert names(request) == {"rani.manager": "ASSIGNED"}
    with pytest.raises(services.NotAnApprover):
        decide(office.tenant, office.people["rani.head"], request)
    with office.as_("rani.head"):
        assert not selectors.visible_requests(office.ctx("rani.head")).exists()
        assert not selectors.inbox(office.people["rani.head"].pk).exists()
    assert request.actions.get(action="APPROVERS_CHANGED").comment == "Removed: Rani.Head."
    decide(office.tenant, office.people["rani.manager"], request)


def test_the_decision_checks_again_even_before_the_list_is_refreshed(office):
    request = order_of(office)
    # By hand in the database, so that nothing refreshed the waiting step.
    UserRole.objects.filter(user=office.people["rani.head"]).update(valid_from=today() + timedelta(days=9))
    assert names(request) == {"rani.head": "ASSIGNED"}
    with pytest.raises(services.NotAnApprover):
        decide(office.tenant, office.people["rani.head"], request)


def test_a_new_head_finds_the_orders_that_already_wait(office):
    request = order_of(office)
    new = office.person("new.head", None, "RANI")
    grant_role(office.tenant["group"].pk, RoleGrant(new.pk, "BUSINESS_HEAD", "Appointed today"))
    assert names(request) == {"rani.head": "ASSIGNED", "new.head": "ASSIGNED"}
    assert Notification.objects.filter(recipient=new, type_code="approvals.step_waiting").count() == 1
    decide(office.tenant, new, request)


def test_the_job_notices_what_changed_by_date(office):
    request = order_of(office)
    BusinessTeamMember.objects.filter(user=office.people["amit.head"]).update(
        business_team=office.team("RANI")
    )
    with use_context(JOB):
        first, second = services.process_deadlines(), services.process_deadlines()
    assert (first.refreshed, first.errors, second.refreshed) == (1, 0, 0)
    assert names(request) == {"rani.head": "ASSIGNED", "amit.head": "ASSIGNED"}


def test_when_nobody_is_left_the_step_goes_to_management_at_once(office):
    request = order_of(office)
    end_role(office, "rani.head")
    assert names(request) == {"director": "ESCALATION"}
    step = request.steps.get()
    assert step.escalated_at < step.due_at
    told = Notification.objects.get(recipient=office.people["director"], type_code="approvals.escalated")
    assert "Nobody else can decide" in told.body
    decide(office.tenant, office.people["director"], request)


def test_administrators_hear_when_not_even_management_is_left(office):
    request = order_of(office)
    end_role(office, "director")
    end_role(office, "rani.head")
    assert names(request) == {}
    told = Notification.objects.get(recipient=office.people["admin"], type_code="access.no_approver")
    assert request.subject_ref in told.title
    with use_context(JOB):
        services.process_deadlines()
    assert Notification.objects.filter(type_code="access.no_approver").count() == 1
    # A new Management user picks it up without anyone sending the order again.
    office.person("new.director", "MANAGEMENT")
    assert names(request) == {"new.director": "ESCALATION"}


def test_a_later_step_without_approvers_goes_to_management(office):
    request = order_of(office, doc_type="BOM")
    end_role(office, "rani.head")
    request = decide(office.tenant, office.people["auditor"], request)
    assert names(request, 2) == {"director": "ESCALATION"}


# --- stand-ins -----------------------------------------------------------------------------------------
def test_a_stand_in_decides_for_the_approver(office, api):
    request = order_of(office)
    stand_in(office, "rani.head", "amit.head")
    assert names(request) == {"rani.head": "ASSIGNED", "amit.head": "DELEGATION"}

    client = api(office.people["amit.head"])
    [item] = client.get("/api/v1/approvals/inbox").json()["results"]
    assert item["on_behalf_of"] == "Rani.Head"
    detail = client.get(f"/api/v1/approvals/requests/{request.pk}").json()
    assert detail["available_actions"] == ["approve", "reject", "return"]
    done = client.post(
        f"/api/v1/approvals/requests/{request.pk}/approve", {"row_version": detail["row_version"]}
    ).json()
    last = done["actions"][-1]
    assert (last["actor"]["display_name"], last["on_behalf_of"]["display_name"]) == ("Amit.Head", "Rani.Head")
    told = Notification.objects.get(recipient=office.people["amit.head"], type_code="approvals.step_waiting")
    assert "You stand in for Rani.Head." in told.body


def test_a_stand_in_gets_no_wider_data(office):
    from fortunex.platform.documents.services import documents
    from tests.integration.scope_support import order

    doc, _ = office.read("rani", "rani.csv", order("Falabella", "PO-1"))
    stand_in(office, "rani.head", "amit.head")
    with office.as_("amit.head"):
        assert doc not in documents()


def test_first_decision_counts_and_the_approver_keeps_the_right(office):
    request = order_of(office)
    stand_in(office, "rani.head", "amit.head")
    stale = request.row_version
    decide(office.tenant, office.people["rani.head"], request)
    with pytest.raises((InvalidStateTransition, services.ConcurrencyConflict)):
        decide(office.tenant, office.people["amit.head"], request, version=stale)


def test_a_stand_in_for_the_maker_gains_nothing(office):
    """The Business Head sends an order: their own stand-in must not approve it for them."""
    office.person("rani.manager", "MERCH_MANAGER", "RANI")
    stand_in(office, "rani.head", "amit.head")
    assert names(order_of(office, by="rani.head")) == {"rani.manager": "ASSIGNED"}


def test_a_stand_in_never_approves_what_they_sent(office):
    stand_in(office, "rani.head", "amit.head")
    assert names(order_of(office, by="amit.head")) == {"rani.head": "ASSIGNED"}


def test_a_stand_in_cannot_pass_it_on(office):
    stand_in(office, "rani.head", "amit.head")
    stand_in(office, "amit.head", "commercial")
    assert set(names(order_of(office))) == {"rani.head", "amit.head"}


def test_one_person_is_not_two_approvers_through_a_stand_in(office):
    """The director stands in for the Business Head; the second step needs somebody else."""
    stand_in(office, "rani.head", "director")
    request = decide(office.tenant, office.people["director"], order_of(office, doc_type="ORDER_COSTING"))
    with pytest.raises(services.DistinctApproverRequired):
        decide(office.tenant, office.people["director"], request)

    stand_in(office, "director", "commercial")
    with pytest.raises(services.DistinctApproverRequired):  # nor the director's own stand-in
        decide(office.tenant, office.people["commercial"], request)


def test_ending_a_stand_in_or_the_role_behind_it_works_at_once(office):
    first, second = order_of(office), order_of(office)
    row = stand_in(office, "rani.head", "amit.head")
    with office.as_("rani.head"):
        end_delegation(row.pk, reason="Back at work", expected_version=row.row_version)
    assert names(first) == names(second) == {"rani.head": "ASSIGNED"}

    stand_in(office, "rani.head", "amit.head")
    assert len(names(first)) == 2
    end_role(office, "rani.head")
    assert names(first) == {"director": "ESCALATION"}


def test_a_planned_stand_in_starts_and_ends_by_date(office, monkeypatch):
    request = order_of(office)
    start = today() + timedelta(days=3)
    stand_in(office, "rani.head", "amit.head", starts_on=start, ends_on=start + timedelta(days=1))
    real = timezone.localdate()
    for day, count in ((2, 1), (3, 2), (4, 2), (5, 1)):
        monkeypatch.setattr(timezone, "localdate", lambda day=day: real + timedelta(days=day))
        with use_context(JOB):
            services._refresh([request.steps.get().pk], timezone.now())
        assert len(names(request)) == count, day


def test_handing_over_one_role_or_one_company_only(office):
    director = office.people["director"]
    grant_role(office.tenant["group"].pk, RoleGrant(director.pk, "COMMERCIAL_HEAD", "Covers both"))
    office.person("deputy", "MERCHANT")
    stand_in(office, "director", "deputy", role_code="COMMERCIAL_HEAD")
    assert set(names(order_of(office, doc_type="PARTY"))) == {"commercial", "director", "deputy"}
    assert set(names(order_of(office, doc_type="SALES_CONTRACT"))) == {"director"}

    Delegation.objects.update(company=office.tenant["ig"])
    assert set(names(order_of(office, doc_type="PARTY"))) == {"commercial", "director"}


def test_who_may_not_stand_in(office):
    with pytest.raises(RoleConflictFound):
        stand_in(office, "rani.head", "admin")  # could give access and use it
    with pytest.raises(RoleConflictFound):
        stand_in(office, "rani.head", "auditor")  # would second-approve a BOM they audit
    with pytest.raises(ValidationFailed):
        stand_in(office, "rani.head", "rani.head")
    office.person("dubai", "MERCHANT", company="ig")
    with pytest.raises(ValidationFailed):
        stand_in(office, "rani.head", "dubai")
    with pytest.raises(delegations.NothingToHandOver):
        stand_in(office, "rani", "amit")


def test_a_conflicting_role_received_later_stops_the_stand_in(office):
    office.person("helper", None)
    stand_in(office, "rani.head", "helper")
    assert "helper" in names(order_of(office))
    grant_role(office.tenant["group"].pk, RoleGrant(office.people["helper"].pk, "INTERNAL_AUDIT", "New task"))
    assert "helper" not in names(order_of(office))


def test_periods(office):
    with pytest.raises(ValidationFailed):
        stand_in(office, "rani.head", "amit.head", starts_on=today() - timedelta(days=1))
    with pytest.raises(ValidationFailed):
        stand_in(office, "rani.head", "amit.head", ends_on=today() + timedelta(days=61))
    stand_in(office, "rani.head", "amit.head", ends_on=today() + timedelta(days=60))
    with pytest.raises(delegations.DelegationOverlaps):  # "all approvals" includes this role
        stand_in(office, "rani.head", "commercial", role_code="BUSINESS_HEAD")
    with pytest.raises(IntegrityError), transaction.atomic():  # and the database refuses it too
        Delegation.objects.create(
            group=office.tenant["group"],
            delegator=office.people["rani.head"],
            delegate=office.people["commercial"],
            starts_on=today(),
            ends_on=today(),
            reason="Twice",
        )


def test_hr_arranges_it_for_someone_who_is_ill_but_not_for_themself(office, api):
    office.person("hr", "HR")
    row = stand_in(office, "rani.head", "amit.head", by="hr")
    told = Notification.objects.filter(type_code="access.stand_in").values_list("recipient__email", flat=True)
    assert {e.partition("@")[0] for e in told} == {"rani.head", "amit.head"}
    with pytest.raises(SelfAccessChange):
        stand_in(office, "amit.head", "hr", by="hr")
    with pytest.raises(AccessDenied):
        stand_in(office, "amit.head", "commercial", by="rani")
    with pytest.raises(AccessDenied), office.as_("amit.head"):  # the stand-in sees it, no more
        end_delegation(row.pk, reason="Not wanted", expected_version=1)


def test_stand_in_api(office, api):
    head = api(office.people["rani.head"])
    url = "/api/v1/access/delegations"
    offered = head.get(f"{url}/options").json()
    assert [r["code"] for r in offered["roles"]] == ["BUSINESS_HEAD"]
    assert (offered["can_manage"], offered["approvers"], offered["max_days"]) == (False, [], 60)
    people = {p["display_name"] for p in offered["people"]}
    assert {"Amit.Head", "Commercial"} <= people
    assert not people & {"Rani.Head", "Admin", "Auditor"}
    nothing = api(office.people["rani"]).get(f"{url}/options").json()
    assert (nothing["roles"], nothing["people"], nothing["companies"]) == ([], [], [])
    assert head.get(f"{url}/options?delegator_id={office.people['director'].pk}").status_code == 403

    body = {
        "delegate_id": str(office.people["amit.head"].pk),
        "starts_on": str(today()),
        "ends_on": str(today() + timedelta(days=3)),
        "reason": "Annual leave",
    }
    made = head.post(url, body, format="json")
    assert made.status_code == 201, made.content
    assert (made.json()["status"], made.json()["can_end"]) == ("ACTIVE", True)
    again = head.post(url, body, format="json")
    assert again.json()["code"] == "delegation_overlaps"

    theirs = api(office.people["amit.head"]).get(f"{url}?open=true").json()["results"]
    assert [(r["delegator"]["display_name"], r["can_end"]) for r in theirs] == [("Rani.Head", False)]
    assert api(office.people["rani"]).get(url).json()["count"] == 0
    admin = api(office.people["admin"]).get(url).json()["results"]
    assert admin[0]["can_end"] is True

    end = {"row_version": made.json()["row_version"], "reason": "Back at work"}
    ended = head.post(f"{url}/{made.json()['id']}/end", end, format="json")
    assert ended.json()["status"] == "ENDED"
    assert head.get(f"{url}?open=true").json()["count"] == 0
    hidden = api(office.people["rani"]).post(f"{url}/{made.json()['id']}/end", end, format="json")
    assert hidden.status_code == 404


# --- Management approves powerful roles --------------------------------------------------------------------
def ask(office: World, who: str, role: str, **kwargs) -> tuple[UserRole, ApprovalRequest | None]:
    with office.as_("admin"):
        row = give_role(
            office.tenant["group"].pk,
            RoleGrant(office.people[who].pk, role, "Leads the team from now", **kwargs),
        ).grant
    return row, ApprovalRequest.objects.filter(subject_id=row.pk).first()


def test_which_roles_need_management(office):
    assert {r.code for r in ROLES if r.needs_approval} == {
        "MANAGEMENT",
        "BUSINESS_HEAD",
        "MERCH_MANAGER",
        "INTERNAL_AUDIT",
        "COMMERCIAL_HEAD",
        "ACCOUNTS_HEAD",
        "SYSTEM_ADMIN",
        "FULL_ACCESS",
    }
    office.person("fresh", None)
    row, request = ask(office, "fresh", "MERCHANT")
    assert (row.status, request) == ("ACTIVE", None)


def test_a_powerful_role_counts_only_after_management_approved_it(office):
    office.person("fresh", None, "RANI")
    row, request = ask(office, "fresh", "BUSINESS_HEAD")
    assert (row.status, row.approval_request_id) == ("PENDING_APPROVAL", request.pk)
    assert "Business Head for Fresh" in request.subject_title
    assert "Team Rani" in request.subject_title
    assert names(request) == {"director": "ASSIGNED"}
    waiting = order_of(office)
    assert names(waiting) == {"rani.head": "ASSIGNED"}

    decide(office.tenant, office.people["director"], request)
    row.refresh_from_db()
    assert (row.status, row.valid_from) == ("ACTIVE", today())
    assert names(waiting) == {"rani.head": "ASSIGNED", "fresh": "ASSIGNED"}


def test_nobody_approves_their_own_new_role(office):
    """One of two directors is to become Commercial Head: the other one decides."""
    office.person("second", "MANAGEMENT")
    _, request = ask(office, "director", "COMMERCIAL_HEAD")
    assert names(request) == {"second": "ASSIGNED"}
    with pytest.raises(services.NotAnApprover):
        decide(office.tenant, office.people["director"], request)


@pytest.mark.parametrize(
    ("decision", "status"), [(Decision.REJECT, "REJECTED"), (Decision.RETURN, "REJECTED")]
)
def test_a_refused_role_gives_nothing_and_can_be_asked_again(office, decision, status):
    office.person("fresh", None)
    row, request = ask(office, "fresh", "BUSINESS_HEAD")
    decide(office.tenant, office.people["director"], request, decision, comment="Not yet")
    row.refresh_from_db()
    assert row.status == status
    assert ask(office, "fresh", "BUSINESS_HEAD")[0].status == "PENDING_APPROVAL"


def test_an_ended_request_for_a_role_leaves_the_inbox(office):
    office.person("fresh", None)
    row, request = ask(office, "fresh", "BUSINESS_HEAD")
    with office.as_("admin"):
        revoke_role(office.tenant["group"].pk, row.pk, "Asked by mistake")
    request.refresh_from_db()
    row.refresh_from_db()
    assert (request.status, row.status) == ("CANCELLED", "REVOKED")

    row, request = ask(office, "fresh", "BUSINESS_HEAD")
    with office.as_("admin"):
        services.withdraw(request.pk, expected_version=request.row_version)
    row.refresh_from_db()
    assert (row.status, row.revoke_reason) == ("REVOKED", "Request withdrawn")


def test_the_approval_checks_the_role_again(office):
    fresh = office.person("fresh", None)
    _, request = ask(office, "fresh", "BUSINESS_HEAD")
    type(fresh).objects.filter(pk=fresh.pk).update(is_active=False)
    with pytest.raises(BusinessRuleViolation):
        decide(office.tenant, office.people["director"], request)
    request.refresh_from_db()
    assert request.status == "PENDING"


def test_waiting_roles_already_count_for_forbidden_pairs(office):
    office.person("fresh", None)
    ask(office, "fresh", "BUSINESS_HEAD")
    with pytest.raises(RoleConflictFound):
        ask(office, "fresh", "INTERNAL_AUDIT")


def test_policies_of_the_sop_are_unchanged_by_a_second_run(office):
    before = ApprovalPolicy.objects.count()
    call_command("seed_approval_policies", verbosity=0)
    assert ApprovalPolicy.objects.count() == before == len(POLICIES)

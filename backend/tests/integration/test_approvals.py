"""SOP approval engine against PostgreSQL: flows, SOP rules, deadlines, RLS and the API."""

from __future__ import annotations

from datetime import timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

import pytest
from django.db import DatabaseError, transaction
from django.test import override_settings
from rest_framework.test import APIClient

from fortunex.platform.approvals import events, registry, services
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.approvals.models import ApprovalAction, ApprovalRequest, ApprovalStep
from fortunex.platform.approvals.policies import PolicySpec, StepSpec, create_policy
from fortunex.platform.approvals.ports import reset_approver_directory_cache
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.tenancy.models import BusinessHoliday, Location
from fortunex.shared_kernel.application import authorization
from fortunex.shared_kernel.application import events as event_bus
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import (
    AccessDenied,
    ConcurrencyConflict,
    InvalidStateTransition,
    ValidationFailed,
)

pytestmark = pytest.mark.postgres

SUBJECT = "test.document"


class RecordingHandler:
    def __init__(self) -> None:
        self.completed: list[tuple[str, str]] = []

    def on_approval_completed(self, request: ApprovalRequest) -> None:
        self.completed.append((request.subject_ref, request.status))


@pytest.fixture
def handler():
    h = RecordingHandler()
    registry.register_subject_handler(SUBJECT, h)
    yield h
    registry.unregister_subject_handler(SUBJECT)


@pytest.fixture
def published():
    seen: list[events.ApprovalEvent] = []
    event_bus.subscribe(events.ApprovalEvent, seen.append)
    yield seen
    event_bus.unsubscribe(events.ApprovalEvent, seen.append)


@pytest.fixture
def people(tenant):
    def make(email: str, name: str) -> User:
        user = User.objects.create_user(email=email, display_name=name, group=tenant["group"])
        UserCompanyAccess.objects.create(user=user, company=tenant["fx"], is_default=True)
        return user

    return {
        "maker": tenant["user"],
        "bh": make("bh@fortunex.example", "Business Head"),
        "mgmt": make("mgmt@fortunex.example", "Management"),
        "outsider": make("outsider@fortunex.example", "Other Merchant"),
    }


@pytest.fixture
def dhaka(tenant):
    return Location.objects.create(
        company=tenant["fx"],
        code="DHK",
        name="Dhaka Liaison Office",
        location_type="LIAISON_OFFICE",
        country_code="BD",
        timezone="Asia/Dhaka",
        weekend_days=[5, 6],
    )


def user_step(no: int, user: User, escalate_to: User | None = None, due: int = 0) -> StepSpec:
    return StepSpec(
        step_no=no,
        name=f"Step {no}",
        approver_type="USER",
        approver_user_id=user.pk,
        due_business_days=due,
        escalate_to_user_id=escalate_to.pk if escalate_to else None,
        escalate_after_business_days=1,
    )


@pytest.fixture
def costing_policy(tenant, people, dhaka):
    """Two-step order costing (MER-05 then MGT-02), escalating to Management."""
    return create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="ORDER_COSTING",
            name="Order costing",
            doc_type="ORDER_COSTING",
            calendar_location_id=dhaka.pk,
            steps=[user_step(1, people["bh"], escalate_to=people["mgmt"]), user_step(2, people["mgmt"])],
        ),
    )


def ctx(tenant, user: User) -> RequestContext:
    return RequestContext(
        correlation_id="t",
        user_id=user.pk,
        group_id=tenant["group"].pk,
        company_ids=(tenant["fx"].pk,),
        active_company_id=tenant["fx"].pk,
    )


def submit(tenant, user, doc_type="ORDER_COSTING", ref="CST-0001", **attributes) -> ApprovalRequest:
    with use_context(ctx(tenant, user)):
        return services.submit(
            services.SubmitApproval(
                doc_type=doc_type,
                subject_type=SUBJECT,
                subject_id=uuid4(),
                subject_ref=ref,
                subject_title="Costing for WAL sweater",
                subject_path="/merchandising/costings/x",
                company_id=tenant["fx"].pk,
                attributes=attributes,
            )
        )


def decide(tenant, user, request, decision=Decision.APPROVE, comment="", version=None) -> ApprovalRequest:
    request.refresh_from_db()
    with use_context(ctx(tenant, user)):
        return services.decide(
            request.pk,
            decision,
            expected_version=request.row_version if version is None else version,
            comment=comment,
        )


# --- flows ------------------------------------------------------------------------------------------
def test_submit_activates_first_step_with_deadline_and_approvers(
    tenant, people, costing_policy, handler, published
):
    request = submit(tenant, people["maker"])

    steps = list(request.steps.order_by("step_no"))
    assert request.status == "PENDING"
    assert request.current_step_no == 1
    assert request.time_zone == "Asia/Dhaka"
    assert [s.status for s in steps] == ["PENDING", "WAITING"]
    assert list(steps[0].approvers.values_list("user_id", flat=True)) == [people["bh"].pk]
    assert steps[0].due_at is not None
    assert steps[0].escalate_at > steps[0].due_at
    assert steps[1].escalate_at is None
    assert [a.action for a in request.actions.all()] == ["SUBMITTED"]
    assert [type(e).__name__ for e in published] == ["ApprovalStepActivated"]
    assert published[0].approver_ids == (people["bh"].pk,)


def test_two_step_approval_completes_and_notifies_subject(tenant, people, costing_policy, handler, published):
    request = submit(tenant, people["maker"])
    request = decide(tenant, people["bh"], request, comment="Margin OK")
    assert request.current_step_no == 2
    assert request.steps.get(step_no=2).approvers.get().user_id == people["mgmt"].pk

    request = decide(tenant, people["mgmt"], request)
    request.refresh_from_db()
    assert request.status == "APPROVED"
    assert request.completed_at is not None
    assert handler.completed == [("CST-0001", "APPROVED")]
    assert [a.action for a in request.actions.order_by("occurred_at", "created_at")] == [
        "SUBMITTED",
        "APPROVED",
        "APPROVED",
    ]
    assert type(published[-1]).__name__ == "ApprovalCompleted"
    assert published[-1].decided_by_id == people["mgmt"].pk


def test_maker_cannot_approve_own_document(tenant, people, costing_policy, handler):
    request = submit(tenant, people["maker"])
    with pytest.raises(services.MakerCannotApprove):
        decide(tenant, people["maker"], request)


def test_requester_is_never_an_approver(tenant, people, handler):
    create_policy(
        tenant["group"].pk,
        PolicySpec(code="SELF", name="Self", doc_type="SALE_ORDER", steps=[user_step(1, people["maker"])]),
    )
    with pytest.raises(services.NoEligibleApprover):
        submit(tenant, people["maker"], doc_type="SALE_ORDER")


def test_only_assigned_approvers_can_decide(tenant, people, costing_policy, handler):
    request = submit(tenant, people["maker"])
    with pytest.raises(services.NotAnApprover):
        decide(tenant, people["outsider"], request)
    with pytest.raises(services.NotAnApprover):
        decide(tenant, people["mgmt"], request)  # step 2 approver cannot decide step 1


def test_reject_needs_a_reason_and_ends_the_request(tenant, people, costing_policy, handler):
    request = submit(tenant, people["maker"])
    with pytest.raises(ValidationFailed):
        decide(tenant, people["bh"], request, Decision.REJECT)

    decide(tenant, people["bh"], request, Decision.REJECT, comment="CM too high")
    request.refresh_from_db()
    assert request.status == "REJECTED"
    assert list(request.steps.order_by("step_no").values_list("status", flat=True)) == [
        "REJECTED",
        "CANCELLED",
    ]
    assert handler.completed == [("CST-0001", "REJECTED")]
    with pytest.raises(InvalidStateTransition):
        decide(tenant, people["mgmt"], request)


def test_returned_document_can_be_resubmitted(tenant, people, costing_policy, handler):
    first = submit(tenant, people["maker"])
    decide(tenant, people["bh"], first, Decision.RETURN, comment="Add the wash cost")
    first.refresh_from_db()
    assert first.status == "RETURNED"
    with use_context(ctx(tenant, people["maker"])):
        again = services.submit(
            services.SubmitApproval(
                doc_type="ORDER_COSTING",
                subject_type=SUBJECT,
                subject_id=first.subject_id,
                subject_ref="CST-0001",
                company_id=tenant["fx"].pk,
            )
        )
    assert again.pk != first.pk
    assert again.status == "PENDING"


def test_only_one_pending_request_per_document(tenant, people, costing_policy, handler):
    request = submit(tenant, people["maker"])
    with use_context(ctx(tenant, people["maker"])), pytest.raises(services.ApprovalAlreadyPending):
        services.submit(
            services.SubmitApproval(
                doc_type="ORDER_COSTING",
                subject_type=SUBJECT,
                subject_id=request.subject_id,
                subject_ref="CST-0001",
                company_id=tenant["fx"].pk,
            )
        )


def test_stale_screen_cannot_decide(tenant, people, costing_policy, handler):
    request = submit(tenant, people["maker"])
    with pytest.raises(ConcurrencyConflict):
        decide(tenant, people["bh"], request, version=request.row_version - 1)


def test_one_person_cannot_decide_two_steps(tenant, people, handler):
    create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="TWICE",
            name="Same approver twice",
            doc_type="BOM",
            steps=[user_step(1, people["bh"]), user_step(2, people["bh"])],
        ),
    )
    request = submit(tenant, people["maker"], doc_type="BOM")
    decide(tenant, people["bh"], request)
    with pytest.raises(services.DistinctApproverRequired):
        decide(tenant, people["bh"], request)


def test_withdraw_is_for_the_requester_only(tenant, people, costing_policy, handler):
    request = submit(tenant, people["maker"])
    with use_context(ctx(tenant, people["bh"])), pytest.raises(services.NotTheRequester):
        services.withdraw(request.pk, expected_version=request.row_version)
    with use_context(ctx(tenant, people["maker"])):
        services.withdraw(request.pk, expected_version=request.row_version, comment="Wrong style")
    request.refresh_from_db()
    assert request.status == "CANCELLED"
    assert handler.completed == [("CST-0001", "CANCELLED")]


def test_module_can_cancel_without_being_called_back(tenant, people, costing_policy, handler):
    request = submit(tenant, people["maker"])
    with use_context(ctx(tenant, people["maker"])):
        services.cancel_for_subject(SUBJECT, request.subject_id, reason="Sale order deleted")
    request.refresh_from_db()
    assert request.status == "CANCELLED"
    assert handler.completed == []


def test_company_must_be_accessible(tenant, people, costing_policy, handler):
    with use_context(ctx(tenant, people["maker"])), pytest.raises(AccessDenied):
        services.submit(
            services.SubmitApproval(
                doc_type="ORDER_COSTING",
                subject_type=SUBJECT,
                subject_id=uuid4(),
                subject_ref="X",
                company_id=tenant["ig"].pk,
            )
        )


def test_unregistered_subject_type_is_refused(tenant, people, costing_policy):
    with use_context(ctx(tenant, people["maker"])), pytest.raises(registry.UnknownSubjectType):
        services.submit(
            services.SubmitApproval(
                doc_type="ORDER_COSTING",
                subject_type="mer.unknown_doc",
                subject_id=uuid4(),
                subject_ref="X",
                company_id=tenant["fx"].pk,
            )
        )


# --- policy selection and approver resolution ---------------------------------------------------------
def test_condition_selects_the_matching_policy(tenant, people, handler):
    create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="SO_DEFAULT", name="Default", doc_type="SALE_ORDER", steps=[user_step(1, people["bh"])]
        ),
    )
    create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="SO_CMPT",
            name="CMPT orders",
            doc_type="SALE_ORDER",
            priority=10,
            condition={"order_type": "CMPT"},
            steps=[user_step(1, people["mgmt"])],
        ),
    )
    assert submit(tenant, people["maker"], "SALE_ORDER", "SO-1", order_type="CMPT").policy_code == "SO_CMPT"
    assert submit(tenant, people["maker"], "SALE_ORDER", "SO-2", order_type="FOB").policy_code == "SO_DEFAULT"


def test_missing_policy_is_a_clear_error(tenant, people, handler):
    with pytest.raises(services.NoApplicablePolicy):
        submit(tenant, people["maker"], doc_type="RMPO")


class FakeDirectory:
    holders: dict[str, set] = {}

    def users_with_roles(self, *, group_id, company_id, roles, scope, attributes):
        return set().union(*(self.holders.get(r, set()) for r in roles))


def role_policy(tenant):
    return create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="SALE_ORDER",
            name="Sale Order",
            doc_type="SALE_ORDER",
            steps=[
                StepSpec(
                    step_no=1,
                    name="BH / MM approval",
                    approver_type="ROLE",
                    approver_roles=("BUSINESS_HEAD", "MERCH_MANAGER"),
                    approver_scope="BUSINESS_TEAM",
                    escalate_to_roles=("MANAGEMENT",),
                )
            ],
        ),
    )


def test_role_steps_need_the_role_directory(tenant, people, handler):
    role_policy(tenant)
    reset_approver_directory_cache()
    with pytest.raises(services.ApproverDirectoryUnavailable):
        submit(tenant, people["maker"], doc_type="SALE_ORDER")


@override_settings(FORTUNEX={"APPROVER_DIRECTORY": "tests.integration.test_approvals.FakeDirectory"})
def test_role_steps_resolve_through_the_directory(tenant, people, handler):
    reset_approver_directory_cache()
    FakeDirectory.holders = {
        "BUSINESS_HEAD": {people["bh"].pk, people["maker"].pk},
        "MANAGEMENT": {people["mgmt"].pk},
    }
    try:
        role_policy(tenant)
        request = submit(tenant, people["maker"], doc_type="SALE_ORDER", business_team_id="AMIT")
        step = request.steps.get()
        # The maker holds BUSINESS_HEAD too, but is never an approver of their own document.
        assert list(step.approvers.values_list("user_id", flat=True)) == [people["bh"].pk]
    finally:
        reset_approver_directory_cache()


# --- deadlines (R41) --------------------------------------------------------------------------------
def test_reminder_then_escalation_once_each(tenant, people, costing_policy, handler, published):
    request = submit(tenant, people["maker"])
    step = request.steps.get(step_no=1)
    published.clear()

    job = RequestContext(correlation_id="job", channel="job")
    with use_context(job):
        early = services.process_deadlines(now=step.due_at - timedelta(minutes=1))
        assert (early.reminded, early.escalated) == (0, 0)

        due = services.process_deadlines(now=step.due_at + timedelta(minutes=1))
        assert (due.reminded, due.escalated) == (1, 0)

        late = services.process_deadlines(now=step.escalate_at + timedelta(minutes=1))
        assert (late.reminded, late.escalated) == (0, 1)

        again = services.process_deadlines(now=step.escalate_at + timedelta(days=3))
        assert (again.reminded, again.escalated, again.errors) == (0, 0, 0)

    step.refresh_from_db()
    assert step.reminded_at
    assert step.escalated_at
    assert set(step.approvers.values_list("user_id", "source")) == {
        (people["bh"].pk, "ASSIGNED"),
        (people["mgmt"].pk, "ESCALATION"),
    }
    assert [type(e).__name__ for e in published] == ["ApprovalReminderDue", "ApprovalEscalated"]

    # Management can now decide the escalated step.
    decide(tenant, people["mgmt"], request)
    assert request.steps.get(step_no=1).decided_by_id == people["mgmt"].pk


def test_escalation_without_target_is_recorded_once(tenant, people, handler):
    create_policy(
        tenant["group"].pk,
        PolicySpec(
            code="NO_TARGET",
            name="Escalates to the requester only",
            doc_type="PARTY",
            steps=[user_step(1, people["bh"], escalate_to=people["maker"])],
        ),
    )
    request = submit(tenant, people["maker"], doc_type="PARTY")
    step = request.steps.get()
    with use_context(RequestContext(correlation_id="job", channel="job")):
        result = services.process_deadlines(now=step.escalate_at + timedelta(minutes=1))
        again = services.process_deadlines(now=step.escalate_at + timedelta(minutes=2))
    assert result.escalation_failed == 1
    assert again.escalation_failed == 0
    assert request.actions.filter(action="ESCALATION_FAILED").count() == 1


def test_holidays_move_the_deadline(tenant, people, costing_policy, dhaka, handler):
    first = submit(tenant, people["maker"], ref="A")
    due_day = first.steps.get(step_no=1).due_at

    local_day = due_day.astimezone(ZoneInfo("Asia/Dhaka")).date()
    BusinessHoliday.objects.create(
        group=tenant["group"], location=dhaka, holiday_date=local_day, name="Holiday"
    )
    second = submit(tenant, people["maker"], ref="B")
    assert second.steps.get(step_no=1).due_at > due_day


# --- database guarantees ----------------------------------------------------------------------------
def test_timeline_is_append_only(tenant, people, costing_policy, handler):
    request = submit(tenant, people["maker"])
    with pytest.raises(DatabaseError), transaction.atomic():
        ApprovalAction.objects.filter(request=request).update(comment="rewritten")
    with pytest.raises(DatabaseError), transaction.atomic():
        ApprovalAction.objects.filter(request=request).delete()


def test_requests_are_isolated_by_company(tenant, people, costing_policy, handler, as_app_role):
    submit(tenant, people["maker"])
    other = RequestContext(correlation_id="t", group_id=tenant["group"].pk, company_ids=(tenant["ig"].pk,))
    with as_app_role(other):
        assert ApprovalRequest.objects.count() == 0
        assert ApprovalStep.objects.count() == 0
    with as_app_role(ctx(tenant, people["maker"])):
        assert ApprovalRequest.objects.count() == 1


# --- API --------------------------------------------------------------------------------------------
@pytest.fixture
def api(token_validator, make_token):
    def client_for(user: User) -> APIClient:
        client = APIClient()
        # A stable Entra object id per person: the first sign-in binds it to the account.
        token = make_token(oid=str(uuid5(NAMESPACE_URL, user.email)), preferred_username=user.email)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return client

    return client_for


def test_inbox_detail_and_approve_through_api(tenant, people, costing_policy, handler, api):
    request = submit(tenant, people["maker"])
    bh = api(people["bh"])

    inbox = bh.get("/api/v1/approvals/inbox")
    assert inbox.status_code == 200, inbox.content
    [item] = inbox.json()["results"]
    assert item["request"]["subject_ref"] == "CST-0001"
    assert item["name"] == "Step 1"

    detail = bh.get(f"/api/v1/approvals/requests/{request.pk}").json()
    assert detail["available_actions"] == ["approve", "reject", "return"]
    assert [s["status"] for s in detail["steps"]] == ["PENDING", "WAITING"]

    stale = bh.post(f"/api/v1/approvals/requests/{request.pk}/approve", {"row_version": 1})
    assert stale.status_code == 409
    assert stale.json()["code"] == "concurrency_conflict"

    ok = bh.post(
        f"/api/v1/approvals/requests/{request.pk}/approve",
        {"row_version": detail["row_version"], "comment": "OK"},
    )
    assert ok.status_code == 200, ok.content
    assert ok.json()["current_step_no"] == 2
    assert ok.json()["available_actions"] == []
    assert bh.get("/api/v1/approvals/inbox").json()["count"] == 0
    assert api(people["mgmt"]).get("/api/v1/approvals/inbox").json()["count"] == 1


def test_api_errors_use_problem_codes(tenant, people, costing_policy, handler, api):
    request = submit(tenant, people["maker"])
    version = ApprovalRequest.objects.get(pk=request.pk).row_version
    maker = api(people["maker"])
    resp = maker.post(f"/api/v1/approvals/requests/{request.pk}/approve", {"row_version": version})
    assert resp.status_code == 403
    assert resp.json()["code"] == "maker_cannot_approve"

    resp = api(people["bh"]).post(f"/api/v1/approvals/requests/{request.pk}/reject", {"row_version": version})
    assert resp.status_code == 400
    assert "comment" in resp.json()["errors"]


def test_requests_are_visible_only_to_people_involved(tenant, people, costing_policy, handler, api):
    request = submit(tenant, people["maker"])
    assert api(people["outsider"]).get(f"/api/v1/approvals/requests/{request.pk}").status_code == 404
    mine = api(people["maker"]).get("/api/v1/approvals/requests?box=submitted").json()
    assert [r["id"] for r in mine["results"]] == [str(request.pk)]
    assert api(people["outsider"]).get("/api/v1/approvals/requests").json()["count"] == 0


def test_policies_are_readable_but_writes_need_permission(tenant, people, costing_policy, api):
    client = api(people["maker"])
    listing = client.get("/api/v1/approvals/policies")
    assert listing.status_code == 200
    assert [p["code"] for p in listing.json()["results"]] == ["ORDER_COSTING"]

    payload = {
        "code": "RMPO",
        "name": "Supplier PO",
        "doc_type": "RMPO",
        "steps": [
            {"step_no": 1, "name": "BH", "approver_type": "USER", "approver_user_id": str(people["bh"].pk)}
        ],
    }
    assert client.post("/api/v1/approvals/policies", payload, format="json").status_code == 403

    class AllowAll:
        def has_permission(self, ctx, permission, *, company_id=None):
            return True

    previous = authorization.get_permission_checker()
    authorization.set_permission_checker(AllowAll())
    try:
        created = client.post("/api/v1/approvals/policies", payload, format="json")
        assert created.status_code == 201, created.content
        assert created.json()["steps"][0]["approver_user_id"] == str(people["bh"].pk)

        bad = client.post(
            "/api/v1/approvals/policies",
            {**payload, "code": "RMPO2", "steps": [{**payload["steps"][0], "step_no": 2}]},
            format="json",
        )
        assert bad.status_code == 400
        assert "steps" in bad.json()["errors"]
    finally:
        authorization.set_permission_checker(previous)


def test_holiday_calendar_api(tenant, people, dhaka, api):
    client = api(people["maker"])
    assert client.get("/api/v1/tenancy/holidays").status_code == 200
    body = {"holiday_date": "2026-12-16", "name": "Victory Day", "location_id": str(dhaka.pk)}
    assert client.post("/api/v1/tenancy/holidays", body, format="json").status_code == 403

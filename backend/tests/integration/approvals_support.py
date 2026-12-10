"""Approval fixtures and helpers shared by integration tests (registered in conftest.py)."""

from __future__ import annotations

from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from rest_framework.test import APIClient

from fortunex.platform.approvals import events, registry, services
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.approvals.models import ApprovalRequest
from fortunex.platform.approvals.policies import PolicySpec, StepSpec, create_policy
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.tenancy.models import Location
from fortunex.shared_kernel.application import events as event_bus
from fortunex.shared_kernel.application.context import RequestContext, use_context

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


@pytest.fixture
def api(token_validator, make_token):
    def client_for(user: User) -> APIClient:
        client = APIClient()
        # A stable Entra object id per person: the first sign-in binds it to the account.
        token = make_token(oid=str(uuid5(NAMESPACE_URL, user.email)), preferred_username=user.email)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return client

    return client_for

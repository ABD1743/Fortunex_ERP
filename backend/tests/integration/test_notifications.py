"""Notification framework against PostgreSQL: approval notifications, preferences, e-mail dispatch,
retention, row-level security and the API."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from uuid import uuid4

import pytest
from django.conf import settings
from django.test import override_settings
from django.utils import timezone

from fortunex.platform.approvals import services as approvals
from fortunex.platform.approvals.domain.rules import Decision
from fortunex.platform.identity.models import UserCompanyAccess
from fortunex.platform.notifications import services
from fortunex.platform.notifications.channels.base import (
    EmailMessage,
    PermanentDeliveryError,
    TemporaryDeliveryError,
    reset_email_sender_cache,
)
from fortunex.platform.notifications.domain.rules import MAX_ATTEMPTS, Category
from fortunex.platform.notifications.models import Notification, NotificationDelivery
from fortunex.platform.notifications.types import NotificationType, register_type, unregister_type
from fortunex.shared_kernel.application import authorization
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import NotFound
from tests.integration.approvals_support import ctx, decide, submit

pytestmark = pytest.mark.postgres

TEST_TYPE = "tests.ping"


class FakeSender:
    """E-mail sender for tests; ``fail`` decides what the next sends do."""

    sent: list[EmailMessage] = []
    fail: Exception | None = None

    def send(self, message: EmailMessage) -> None:
        if FakeSender.fail is not None:
            raise FakeSender.fail
        FakeSender.sent.append(message)


SENDER = "tests.integration.test_notifications.FakeSender"


@pytest.fixture
def email() -> Iterator[type[FakeSender]]:
    FakeSender.sent = []
    FakeSender.fail = None
    reset_email_sender_cache()
    with override_settings(
        FORTUNEX={**settings.FORTUNEX, "EMAIL_SENDER": SENDER, "WEB_BASE_URL": "https://erp.fortunex.example"}
    ):
        yield FakeSender
    reset_email_sender_cache()


@pytest.fixture
def test_type() -> Iterator[str]:
    register_type(NotificationType(TEST_TYPE, Category.SYSTEM, "Test", "For tests"))
    yield TEST_TYPE
    unregister_type(TEST_TYPE)


def inbox(user) -> list[Notification]:
    return list(Notification.objects.filter(recipient=user).order_by("created_at"))


JOB = RequestContext(correlation_id="job", channel="job")


# --- approval notifications ------------------------------------------------------------------------
def test_approval_flow_notifies_each_approver_then_the_requester(
    tenant, people, costing_policy, handler, email
):
    request = submit(tenant, people["maker"])

    [waiting] = inbox(people["bh"])
    assert waiting.type_code == "approvals.step_waiting"
    assert waiting.title == "Approval needed: Order costing CST-0001"
    assert waiting.link == f"/approvals/{request.pk}"
    assert waiting.company_id == tenant["fx"].pk
    assert waiting.read_at is None
    assert waiting.deliveries.get().status == "PENDING"

    decide(tenant, people["bh"], request)
    assert [n.type_code for n in inbox(people["mgmt"])] == ["approvals.step_waiting"]
    assert inbox(people["maker"]) == []

    decide(tenant, people["mgmt"], request, comment="Margin fine")
    [done] = inbox(people["maker"])
    assert done.type_code == "approvals.completed"
    assert done.title == "Order costing CST-0001 approved"
    assert "by Management" in done.body
    assert "Comment: Margin fine" in done.body
    assert inbox(people["outsider"]) == []


def test_rejection_tells_the_requester_but_withdrawal_does_not(tenant, people, costing_policy, handler):
    rejected = submit(tenant, people["maker"], ref="CST-0002")
    decide(tenant, people["bh"], rejected, Decision.REJECT, comment="CM too low")
    [n] = inbox(people["maker"])
    assert n.title == "Order costing CST-0002 rejected"

    withdrawn = submit(tenant, people["maker"], ref="CST-0003")
    withdrawn.refresh_from_db()
    with use_context(ctx(tenant, people["maker"])):
        approvals.withdraw(withdrawn.pk, expected_version=withdrawn.row_version)
    assert len(inbox(people["maker"])) == 1  # nothing new for their own withdrawal


def test_reminder_and_mandatory_escalation_email(tenant, people, costing_policy, handler, email):
    with use_context(ctx(tenant, people["mgmt"])):
        services.set_preferences([("approvals.step_waiting", False)])
    with use_context(ctx(tenant, people["bh"])):
        services.set_preferences([("approvals.reminder", False)])
    request = submit(tenant, people["maker"])
    step = request.steps.get(step_no=1)

    with use_context(JOB):
        approvals.process_deadlines(now=step.due_at + timedelta(minutes=1))
        approvals.process_deadlines(now=step.escalate_at + timedelta(minutes=1))

    bh = {n.type_code: n for n in inbox(people["bh"])}
    assert set(bh) == {"approvals.step_waiting", "approvals.reminder"}
    assert not bh["approvals.reminder"].deliveries.exists()  # bh turned reminder e-mails off

    [escalated] = inbox(people["mgmt"])
    assert escalated.type_code == "approvals.escalated"
    assert "still pending with Business Head" in escalated.body
    assert escalated.deliveries.count() == 1  # mandatory, although mgmt opted out of other e-mails


def test_same_event_twice_creates_one_notification(tenant, people, test_type):
    message = services.Message(
        type_code=test_type,
        recipient_ids=[people["bh"].pk],
        title="Hello",
        dedupe_key="ping:1",
        company_id=tenant["fx"].pk,
    )
    with use_context(ctx(tenant, people["maker"])):
        first = services.notify(message)
        second = services.notify(message)
    assert (first.created, second.created, second.duplicates) == (1, 0, 1)


def test_ineligible_recipients_are_skipped(tenant, people, test_type):
    people["outsider"].is_active = False
    people["outsider"].save()
    no_access = people["mgmt"]
    UserCompanyAccess.objects.filter(user=no_access).delete()
    with use_context(ctx(tenant, people["maker"])):
        result = services.notify(
            services.Message(
                type_code=test_type,
                recipient_ids=[people["bh"].pk, people["outsider"].pk, no_access.pk, uuid4()],
                title="Hello",
                dedupe_key="ping:2",
                company_id=tenant["fx"].pk,
            )
        )
    assert result.created == 1
    assert len(result.skipped) == 3


def test_message_validation(tenant, people, test_type):
    base = {"type_code": test_type, "recipient_ids": [people["bh"].pk], "dedupe_key": "k:1", "title": "T"}
    with use_context(ctx(tenant, people["maker"])):
        for bad in (
            {"link": "https://evil.example/x"},
            {"link": "//evil.example"},
            {"dedupe_key": "has space"},
            {"title": "   "},
        ):
            with pytest.raises(ValueError, match=r"link|dedupe_key|title"):
                services.notify(services.Message(**{**base, **bad}))
        long = services.notify(services.Message(**{**base, "title": "x" * 500, "body": "y" * 5000}))
    assert long.created == 1
    n = inbox(people["bh"])[0]
    assert len(n.title) == 200
    assert n.title.endswith("…")
    assert len(n.body) == 2000


def test_no_email_deliveries_without_a_sender(tenant, people, costing_policy, handler):
    submit(tenant, people["maker"])
    assert not NotificationDelivery.objects.exists()


# --- preferences -----------------------------------------------------------------------------------
def test_preferences_default_change_and_mandatory(tenant, people, costing_policy):
    with use_context(ctx(tenant, people["bh"])):
        before = {p.kind.code: p.email for p in services.my_preferences()}
        assert before["approvals.step_waiting"] is True
        assert before["approvals.escalated"] is True

        after = {p.kind.code: p.email for p in services.set_preferences([("approvals.completed", False)])}
        assert after["approvals.completed"] is False

        with pytest.raises(services.MandatoryEmail):
            services.set_preferences([("approvals.completed", True), ("approvals.escalated", False)])
        # all or nothing: the first change in the refused request was not kept
        assert {p.kind.code: p.email for p in services.my_preferences()}["approvals.completed"] is False


# --- dispatch --------------------------------------------------------------------------------------
@pytest.fixture
def queued(tenant, people, test_type, email):
    with use_context(ctx(tenant, people["maker"])):
        services.notify(
            services.Message(
                type_code=test_type,
                recipient_ids=[people["bh"].pk],
                title="Approval needed <b>now</b>",
                body="Line one\nLine two",
                link="/approvals/x",
                dedupe_key="ping:dispatch",
                company_id=tenant["fx"].pk,
            )
        )
    return NotificationDelivery.objects.get()


def test_dispatch_sends_once(people, queued, email):
    with use_context(JOB):
        first = services.dispatch_due()
        again = services.dispatch_due()
    assert (first.sent, again.sent) == (1, 0)
    [message] = email.sent
    assert message.to == people["bh"].email
    assert message.url == "https://erp.fortunex.example/approvals/x"
    assert "&lt;b&gt;now&lt;/b&gt;" in message.html()
    queued.refresh_from_db()
    assert queued.status == "SENT"
    assert queued.sent_at
    assert queued.attempts == 1


def test_dispatch_retries_temporary_failures_then_gives_up(queued, email):
    email.fail = TemporaryDeliveryError("Graph HTTP 503", retry_after=timedelta(minutes=30))
    with use_context(JOB):
        result = services.dispatch_due()
    queued.refresh_from_db()
    assert result.retried == 1
    assert queued.status == "PENDING"
    assert queued.attempts == 1
    assert queued.next_attempt_at > timezone.now() + timedelta(minutes=29)  # Retry-After honoured
    assert queued.last_error == "Graph HTTP 503"

    with use_context(JOB):
        for _ in range(MAX_ATTEMPTS):
            services.dispatch_due(now=timezone.now() + timedelta(days=2))
    queued.refresh_from_db()
    assert queued.status == "FAILED"
    assert queued.attempts == MAX_ATTEMPTS


def test_dispatch_permanent_failure_and_inactive_recipient(people, queued, email):
    email.fail = PermanentDeliveryError("Graph HTTP 403: ErrorAccessDenied")
    with use_context(JOB):
        result = services.dispatch_due()
    queued.refresh_from_db()
    assert (result.failed, queued.status) == (1, "FAILED")
    assert result.errors

    NotificationDelivery.objects.update(status="PENDING")
    people["bh"].is_active = False
    people["bh"].save()
    with use_context(JOB):
        result = services.dispatch_due()
    queued.refresh_from_db()
    assert (result.skipped, queued.status) == (1, "SKIPPED")


# --- retention -------------------------------------------------------------------------------------
def test_purge_keeps_recent_and_pending(tenant, people, test_type, email):
    with use_context(ctx(tenant, people["maker"])):
        for i in range(3):
            services.notify(
                services.Message(
                    type_code=test_type, recipient_ids=[people["bh"].pk], title=f"N{i}", dedupe_key=f"p:{i}"
                )
            )
    old = timezone.now() - timedelta(days=400)
    n0, n1, n2 = inbox(people["bh"])
    Notification.objects.filter(pk__in=[n0.pk, n1.pk]).update(created_at=old)
    NotificationDelivery.objects.filter(notification=n0).update(status="SENT", sent_at=old, created_at=old)

    with use_context(JOB):
        result = services.purge()
    assert result.notifications == 1  # n1 still has a pending e-mail, n2 is recent
    assert {n.pk for n in inbox(people["bh"])} == {n1.pk, n2.pk}


# --- row-level security ----------------------------------------------------------------------------
def test_only_the_recipient_reads_and_updates(tenant, people, test_type, email, as_app_role):
    with as_app_role(ctx(tenant, people["maker"])):
        result = services.notify(
            services.Message(
                type_code=test_type,
                recipient_ids=[people["bh"].pk],
                title="Private",
                dedupe_key="rls:1",
                company_id=tenant["fx"].pk,
            )
        )
        assert (result.created, result.emails) == (1, 1)  # rows read back and e-mail queued under RLS
        assert services.my_notifications().count() == 0
        n_id = Notification.objects.get().pk  # the producer may see what it created …
        with pytest.raises(NotFound):
            services.mark_read(n_id)  # … but not change it

    with as_app_role(ctx(tenant, people["outsider"])):
        assert Notification.objects.count() == 0

    with as_app_role(ctx(tenant, people["bh"])):
        assert services.unread_count() == 1
        assert services.mark_read(n_id).read_at is not None
        assert services.unread_count() == 0

    no_company = RequestContext(
        correlation_id="t", user_id=people["bh"].pk, group_id=tenant["group"].pk, company_ids=()
    )
    with as_app_role(no_company):
        assert Notification.objects.count() == 0  # lost access to FX: its notifications are hidden


# --- API -------------------------------------------------------------------------------------------
def test_api_inbox_summary_and_read(tenant, people, costing_policy, handler, api):
    submit(tenant, people["maker"], ref="CST-0101")
    submit(tenant, people["maker"], ref="CST-0102")
    bh = api(people["bh"])

    assert bh.get("/api/v1/notifications/summary").json() == {"unread": 2}
    listing = bh.get("/api/v1/notifications/?unread=true")
    assert listing.status_code == 200, listing.content
    first, second = listing.json()["results"]
    assert first["title"].endswith("CST-0102")  # newest first
    assert first["is_read"] is False
    assert first["category"] == "APPROVAL"

    read = bh.post(f"/api/v1/notifications/{first['id']}/read")
    assert read.status_code == 200
    assert read.json()["is_read"] is True
    assert bh.get("/api/v1/notifications/summary").json() == {"unread": 1}
    assert bh.post("/api/v1/notifications/read-all", {}, format="json").json() == {"updated": 1}

    assert api(people["maker"]).post(f"/api/v1/notifications/{second['id']}/read").status_code == 404
    assert bh.get("/api/v1/notifications/?category=bogus").status_code == 400


def test_api_preferences(tenant, people, costing_policy, api):
    bh = api(people["bh"])
    prefs = {p["type_code"]: p for p in bh.get("/api/v1/notifications/preferences").json()}
    assert prefs["approvals.escalated"]["email_mandatory"] is True
    assert prefs["approvals.reminder"]["type_label"] == "Approval due"

    ok = bh.put(
        "/api/v1/notifications/preferences",
        {"preferences": [{"type_code": "approvals.reminder", "email": False}]},
        format="json",
    )
    assert ok.status_code == 200, ok.content
    assert {p["type_code"]: p["email"] for p in ok.json()}["approvals.reminder"] is False

    refused = bh.put(
        "/api/v1/notifications/preferences",
        {"preferences": [{"type_code": "approvals.escalated", "email": False}]},
        format="json",
    )
    assert refused.status_code == 422
    assert refused.json()["code"] == "notification_email_mandatory"

    unknown = bh.put(
        "/api/v1/notifications/preferences",
        {"preferences": [{"type_code": "nope.nothing", "email": False}]},
        format="json",
    )
    assert unknown.status_code == 400
    assert unknown.json()["code"] == "notification_type_unknown"


def test_api_delivery_log_needs_permission(tenant, people, api, monkeypatch):
    client = api(people["bh"])
    assert client.get("/api/v1/notifications/deliveries").status_code == 403

    class AllowDeliveries:
        def has_permission(self, ctx, permission, *, company_id=None):
            return permission == "notifications.view_deliveries"

    authorization.set_permission_checker(AllowDeliveries())
    try:
        assert client.get("/api/v1/notifications/deliveries?status=PENDING").status_code == 200
    finally:
        authorization.set_permission_checker(authorization.DenyAllChecker())

from dataclasses import dataclass
from uuid import uuid4

import pytest

from fortunex.shared_kernel.application import authorization, events
from fortunex.shared_kernel.application.context import RequestContext


@dataclass(frozen=True, kw_only=True)
class Parent(events.DomainEvent):
    value: int


@dataclass(frozen=True, kw_only=True)
class Child(Parent):
    pass


def test_subscribers_receive_event_and_subclasses():
    received = []

    def handler(event):
        received.append(event)

    events.subscribe(Parent, handler)
    events.subscribe(Parent, handler)  # duplicate registration is ignored
    try:
        events.publish(Parent(value=1))
        events.publish(Child(value=2))
    finally:
        events.unsubscribe(Parent, handler)
    assert [e.value for e in received] == [1, 2]
    assert received[1].name == "Child"


def test_failing_subscriber_propagates():
    def boom(event):
        raise RuntimeError("subscriber failed")

    events.subscribe(Parent, boom)
    try:
        with pytest.raises(RuntimeError):
            events.publish(Parent(value=1))
    finally:
        events.unsubscribe(Parent, boom)


def test_permissions_are_denied_until_a_checker_is_installed():
    company = uuid4()
    ctx = RequestContext(correlation_id="t", user_id=uuid4(), company_ids=(company,))
    previous = authorization.get_permission_checker()
    authorization.set_permission_checker(authorization.DenyAllChecker())
    try:
        assert authorization.has_permission(ctx, "approvals.manage_policies") is False
        assert authorization.record_scope(ctx, "documents.view", company_id=company).is_empty
        assert authorization.access_summary(ctx) == authorization.AccessSummary()
    finally:
        authorization.set_permission_checker(previous)


def test_installed_checker_decides_and_anonymous_is_denied():
    class AllowAll:
        def has_permission(self, ctx, permission, *, company_id=None):
            return True

    previous = authorization.get_permission_checker()
    authorization.set_permission_checker(AllowAll())
    try:
        user = RequestContext(correlation_id="t", user_id=uuid4())
        assert authorization.has_permission(user, "approvals.manage_policies") is True
        assert authorization.has_permission(RequestContext(correlation_id="t"), "approvals.view_all") is False
        assert authorization.has_permission(None, "approvals.view_all") is False
    finally:
        authorization.set_permission_checker(previous)


@pytest.mark.parametrize("code", ["Approvals.Manage", "approvals", "approvals.manage-policies", ""])
def test_malformed_permission_codes_are_programming_errors(code):
    with pytest.raises(ValueError, match="Invalid permission code"):
        authorization.has_permission(None, code)

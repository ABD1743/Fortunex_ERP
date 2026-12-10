"""Notification rules, types, e-mail rendering and the Graph sender, without a database or network."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import requests
from azure.core.exceptions import ClientAuthenticationError
from django.test import override_settings

from fortunex.platform.notifications.channels.base import (
    EmailMessage,
    PermanentDeliveryError,
    TemporaryDeliveryError,
)
from fortunex.platform.notifications.channels.graph import GraphEmailSender
from fortunex.platform.notifications.domain.rules import (
    MAX_RETRY_AFTER,
    Category,
    is_internal_link,
    retry_delay,
)
from fortunex.platform.notifications.types import (
    NotificationType,
    UnknownNotificationType,
    get_type,
    register_type,
    unregister_type,
)


# --- rules -----------------------------------------------------------------------------------------
def test_retry_delay_backs_off_and_honours_retry_after():
    assert [retry_delay(n).total_seconds() / 60 for n in range(1, 7)] == [1, 5, 15, 60, 240, 240]
    assert retry_delay(1, timedelta(minutes=30)) == timedelta(minutes=30)
    assert retry_delay(3, timedelta(seconds=5)) == timedelta(minutes=15)  # shorter hint ignored
    assert retry_delay(1, timedelta(days=3)) == MAX_RETRY_AFTER
    with pytest.raises(ValueError, match="at least 1"):
        retry_delay(0)


@pytest.mark.parametrize(
    ("link", "ok"),
    [
        ("", True),
        ("/approvals/123", True),
        ("/notifications?tab=all", True),
        ("https://evil.example", False),
        ("//evil.example/x", False),
        ("approvals/123", False),
        ("/a b", False),
        ("/a\nb", False),
        ("/a\\b", False),
        ("/" + "x" * 600, False),
    ],
)
def test_links_stay_inside_the_web_app(link, ok):
    assert is_internal_link(link) is ok


# --- types -----------------------------------------------------------------------------------------
def test_type_registration_rules():
    with pytest.raises(ValueError, match="Invalid notification type code"):
        NotificationType("NoDot", Category.SYSTEM, "x", "y")
    with pytest.raises(ValueError, match="mandatory"):
        NotificationType(
            "unit.mandatory", Category.SYSTEM, "x", "y", email_default=False, email_mandatory=True
        )

    kind = NotificationType("unit.hello", Category.SYSTEM, "Hello", "Test")
    register_type(kind)
    try:
        register_type(kind)  # the same definition again is harmless
        assert get_type("unit.hello") is kind
        with pytest.raises(ValueError, match="already registered"):
            register_type(NotificationType("unit.hello", Category.AI, "Other", "Test"))
    finally:
        unregister_type("unit.hello")
    with pytest.raises(UnknownNotificationType):
        get_type("unit.hello")


# --- e-mail rendering ------------------------------------------------------------------------------
MESSAGE = EmailMessage(
    to="bh@fortunex.example",
    subject="Approval needed",
    title='Approval <script>alert("x")</script>',
    body="Line one & more\n\nLine <b>two</b>",
    url="https://erp.fortunex.example/approvals/1",
    reference="n-1",
)


def test_html_escapes_everything_from_the_notification():
    html = MESSAGE.html()
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "Line one &amp; more" in html
    assert "Line &lt;b&gt;two&lt;/b&gt;" in html
    assert 'href="https://erp.fortunex.example/approvals/1"' in html


def test_text_version_has_the_link():
    text = MESSAGE.text()
    assert text.startswith('Approval <script>alert("x")</script>')
    assert "Open in Fortunex ERP: https://erp.fortunex.example/approvals/1" in text


# --- Graph sender ----------------------------------------------------------------------------------
class FakeCredential:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def get_token(self, scope: str) -> Any:
        if self.error:
            raise self.error
        assert scope == "https://graph.microsoft.com/.default"
        return SimpleNamespace(token="token-123")


class FakeSession:
    def __init__(
        self, status: int = 202, json: Any = None, headers: dict[str, str] | None = None, error=None
    ):
        self.status, self.json_body, self.headers, self.error = status, json, headers or {}, error
        self.calls: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> Any:
        self.calls.append({"url": url, **kwargs})
        if self.error:
            raise self.error
        body = self.json_body

        def _json() -> Any:
            if body is None:
                raise ValueError("no json")
            return body

        return SimpleNamespace(status_code=self.status, headers=self.headers, json=_json)


MAILBOX = {"NOTIFY_MAILBOX": "erp-notifications@fortunex.example", "EMAIL_SENDER": ""}


def sender(session: FakeSession, credential: FakeCredential | None = None) -> GraphEmailSender:
    with override_settings(FORTUNEX=MAILBOX):
        return GraphEmailSender(credential=credential or FakeCredential(), session=session)  # type: ignore[arg-type]


def test_graph_sends_html_as_the_mailbox():
    session = FakeSession(202)
    sender(session).send(MESSAGE)
    [call] = session.calls
    assert (
        call["url"] == "https://graph.microsoft.com/v1.0/users/erp-notifications%40fortunex.example/sendMail"
    )
    assert call["headers"]["Authorization"] == "Bearer token-123"
    message = call["json"]["message"]
    assert message["toRecipients"] == [{"emailAddress": {"address": "bh@fortunex.example"}}]
    assert message["body"]["contentType"] == "HTML"
    assert call["json"]["saveToSentItems"] is False


def test_graph_throttling_and_server_errors_are_temporary():
    with pytest.raises(TemporaryDeliveryError) as throttled:
        sender(FakeSession(429, headers={"Retry-After": "120"})).send(MESSAGE)
    assert throttled.value.retry_after == timedelta(seconds=120)
    with pytest.raises(TemporaryDeliveryError):
        sender(FakeSession(503)).send(MESSAGE)
    with pytest.raises(TemporaryDeliveryError):
        sender(FakeSession(error=requests.ConnectionError("down"))).send(MESSAGE)
    with pytest.raises(TemporaryDeliveryError):
        sender(FakeSession(), FakeCredential(ClientAuthenticationError("no identity"))).send(MESSAGE)


def test_graph_refusals_are_permanent():
    refusal = {"error": {"code": "ErrorAccessDenied", "message": "Access is denied."}}
    with pytest.raises(PermanentDeliveryError, match="ErrorAccessDenied"):
        sender(FakeSession(403, json=refusal)).send(MESSAGE)


def test_graph_needs_a_mailbox():
    from django.core.exceptions import ImproperlyConfigured

    with override_settings(FORTUNEX={"NOTIFY_MAILBOX": ""}), pytest.raises(ImproperlyConfigured):
        GraphEmailSender(credential=FakeCredential(), session=FakeSession())  # type: ignore[arg-type]

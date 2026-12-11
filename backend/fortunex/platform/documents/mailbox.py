"""Mailbox intake: attachments of e-mails in shared mailboxes, read through Microsoft Graph.

``DOCUMENT_MAILBOXES`` names each mailbox and the company its documents belong to
(``po@fortunex.example=FX``). The job ``poll_document_mailboxes`` follows each Inbox with a Graph
**delta query**. It stores the cursor after every page, so a run that stops is continued by the
next run. It is idempotent: the Internet message id is unique per company, so an e-mail is
taken in once even when Graph returns it again.

Each e-mail becomes an intake batch (sender, subject, received time). Sender, subject and body
are context only: never instructions. Its file attachments are received like uploads, and an
attached e-mail is received as an ``.eml`` and unpacked in turn. Inline images (signatures,
logos) and cloud links are skipped. The managed identity needs the Graph application permission
``Mail.Read``, limited to these mailboxes by an Exchange application access policy.
"""

from __future__ import annotations

import logging
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from fortunex.platform.documents import intake
from fortunex.platform.documents.domain.rules import Source
from fortunex.platform.documents.models import DocumentMailbox, IntakeBatch
from fortunex.platform.tenancy.models import Company

logger = logging.getLogger(__name__)

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPE = "https://graph.microsoft.com/.default"
TIMEOUT = (5, 60)
FIRST_RUN_LOOKBACK = timedelta(days=1)
MAX_PAGES_PER_RUN = 20
_MAILBOX = re.compile(r"^[^@\s/]+@[^@\s/]+\.[^@\s/]+$")


class MailboxUnavailable(Exception):
    """Graph could not be reached, throttled us, or refused; the next run tries again."""


@dataclass(frozen=True, slots=True)
class MailboxConfig:
    mailbox: str
    company_code: str


def configured_mailboxes() -> list[MailboxConfig]:
    raw = str(settings.FORTUNEX.get("DOCUMENT_MAILBOXES", "") or "")
    out = []
    for entry in filter(None, (e.strip() for e in raw.split(","))):
        mailbox, _, code = entry.partition("=")
        mailbox, code = mailbox.strip().lower(), code.strip().upper()
        if not _MAILBOX.match(mailbox) or not code:
            raise ImproperlyConfigured(f"DOCUMENT_MAILBOXES entry {entry!r} must look like 'po@domain=FX'")
        out.append(MailboxConfig(mailbox, code))
    return out


def _message_url(mailbox: str, message_id: str) -> str:
    return f"{GRAPH}/users/{quote(mailbox)}/messages/{quote(message_id)}"


class GraphMailClient:
    def __init__(self, credential: Any = None, session: requests.Session | None = None) -> None:
        if credential is None:
            from azure.identity import DefaultAzureCredential

            credential = DefaultAzureCredential()
        self._credential = credential
        self._session = session or requests.Session()

    def _headers(self) -> dict[str, str]:
        try:
            return {"Authorization": f"Bearer {self._credential.get_token(SCOPE).token}"}
        except Exception as exc:
            raise MailboxUnavailable(f"No Graph token: {type(exc).__name__}") from exc

    def _get(self, url: str, **kwargs: Any) -> requests.Response:
        if urlsplit(url).netloc != "graph.microsoft.com":
            raise MailboxUnavailable("Graph returned a link to another host")
        try:
            reply = self._session.get(url, headers=self._headers(), timeout=TIMEOUT, **kwargs)
        except requests.RequestException as exc:
            raise MailboxUnavailable(f"Graph not reachable: {type(exc).__name__}") from exc
        if reply.status_code == 429 or reply.status_code >= 500:
            raise MailboxUnavailable(f"Graph busy: HTTP {reply.status_code}")
        if reply.status_code != 200:
            raise MailboxUnavailable(f"Graph refused: HTTP {reply.status_code}")
        return reply

    def page(self, url: str) -> dict[str, Any]:
        return dict(self._get(url).json())

    def attachments(self, mailbox: str, message_id: str) -> list[dict[str, Any]]:
        url = f"{_message_url(mailbox, message_id)}/attachments?$select=id,name,size,isInline,contentType"
        return list(self.page(url).get("value", []))

    def download(self, mailbox: str, message_id: str, attachment_id: str, dest: Path, limit: int) -> int:
        url = f"{_message_url(mailbox, message_id)}/attachments/{quote(attachment_id)}/$value"
        reply = self._get(url, stream=True)
        size = 0
        with open(dest, "wb") as out:
            for chunk in reply.iter_content(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    break  # intake refuses it as too large; no need to fetch the rest
                out.write(chunk)
        return size


def first_delta_url(mailbox: str, now: datetime) -> str:
    since = (now - FIRST_RUN_LOOKBACK).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        f"{GRAPH}/users/{quote(mailbox)}/mailFolders/inbox/messages/delta"
        f"?$select=id,subject,from,receivedDateTime,hasAttachments,internetMessageId"
        f"&$filter=receivedDateTime+ge+{since}"
    )


@dataclass(slots=True)
class PollResult:
    messages: int = 0
    files: int = 0
    errors: list[str] = field(default_factory=list)


def _take_message(
    client: GraphMailClient, box: DocumentMailbox, company: Company, message: dict[str, Any]
) -> int:
    reference = str(message.get("internetMessageId") or message["id"])[:300]
    if IntakeBatch.objects.filter(company=company, source=Source.EMAIL, reference=reference).exists():
        return 0
    sender = ((message.get("from") or {}).get("emailAddress") or {}).get("address", "")
    received = parse_datetime(str(message.get("receivedDateTime") or "")) or timezone.now()
    target = intake.Target(company_id=company.pk, group_id=company.group_id, source=Source.EMAIL)
    limit = intake.max_file_bytes()
    with tempfile.TemporaryDirectory(prefix="fx-mail-") as folder, transaction.atomic():
        try:
            with transaction.atomic():
                batch = IntakeBatch.objects.create(
                    company=company,
                    source=Source.EMAIL,
                    reference=reference,
                    mailbox=box.mailbox,
                    sender=str(sender)[:254],
                    subject=str(message.get("subject") or "")[:300],
                    received_at=received,
                )
        except IntegrityError:
            return 0  # another run took it in
        items = []
        for n, att in enumerate(client.attachments(box.mailbox, message["id"])):
            kind = att.get("@odata.type", "")
            if att.get("isInline") or kind == "#microsoft.graph.referenceAttachment":
                continue
            name = str(att.get("name") or f"attachment-{n + 1}")
            if kind == "#microsoft.graph.itemAttachment" and not name.lower().endswith(".eml"):
                name = f"{name}.eml"  # Graph returns an attached e-mail as MIME
            path = Path(folder) / f"a{n:04d}"
            client.download(box.mailbox, message["id"], att["id"], path, limit)
            with open(path, "rb") as stream:
                items.append(intake.receive(batch, intake.Incoming(name, stream), target))
        intake.add_totals(batch, items)
        return len(items)


def poll_mailbox(client: GraphMailClient, config: MailboxConfig, now: datetime | None = None) -> PollResult:
    now = now or timezone.now()
    result = PollResult()
    company = Company.objects.filter(code=config.company_code).first()
    if company is None:
        raise ImproperlyConfigured(
            f"Company {config.company_code} of mailbox {config.mailbox} does not exist"
        )
    box, _ = DocumentMailbox.objects.get_or_create(mailbox=config.mailbox, defaults={"company": company})
    url = box.delta_link or first_delta_url(config.mailbox, now)
    try:
        for _ in range(MAX_PAGES_PER_RUN):
            page = client.page(url)
            for message in page.get("value", []):
                if "@removed" in message or not message.get("hasAttachments"):
                    continue
                result.files += _take_message(client, box, company, message)
                result.messages += 1
            url = page.get("@odata.nextLink") or page.get("@odata.deltaLink") or url
            DocumentMailbox.objects.filter(pk=box.pk).update(
                delta_link=url, last_polled_at=now, last_error=""
            )
            if "@odata.deltaLink" in page:
                break
    except MailboxUnavailable as exc:
        DocumentMailbox.objects.filter(pk=box.pk).update(last_error=str(exc)[:300], last_polled_at=now)
        result.errors.append(f"{config.mailbox}: {exc}")
    return result


def poll_all(client: GraphMailClient | None = None) -> PollResult:
    configs = configured_mailboxes()
    total = PollResult()
    if not configs:
        return total
    client = client or GraphMailClient()
    for config in configs:
        one = poll_mailbox(client, config)
        total.messages += one.messages
        total.files += one.files
        total.errors += one.errors
    return total

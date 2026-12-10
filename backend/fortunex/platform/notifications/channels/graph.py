"""Microsoft Graph sender: ``POST /users/{mailbox}/sendMail`` as the application.

Authentication uses Azure managed identity in Azure (``AZURE_CLIENT_ID`` names the user-assigned
identity) and the developer's Azure CLI sign-in locally, through ``DefaultAzureCredential``. The
identity needs the Graph application permission ``Mail.Send``, limited by an Exchange application
access policy to the notification mailbox. No secret is stored.
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

import requests
from azure.core.exceptions import ClientAuthenticationError
from azure.identity import DefaultAzureCredential
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from fortunex.platform.notifications.channels.base import (
    EmailMessage,
    PermanentDeliveryError,
    TemporaryDeliveryError,
)

logger = logging.getLogger(__name__)

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPE = "https://graph.microsoft.com/.default"
TIMEOUT = (5, 20)  # connect, read (seconds)
_MAILBOX = re.compile(r"^[^@\s/]+@[^@\s/]+\.[^@\s/]+$")


class GraphEmailSender:
    def __init__(self, *, credential: Any = None, session: requests.Session | None = None) -> None:
        mailbox = str(settings.FORTUNEX.get("NOTIFY_MAILBOX") or "")
        if not _MAILBOX.match(mailbox):
            raise ImproperlyConfigured("FORTUNEX['NOTIFY_MAILBOX'] must be the notification mailbox address.")
        self.mailbox = mailbox
        self.credential = credential or DefaultAzureCredential(exclude_interactive_browser_credential=True)
        self.session = session or requests.Session()

    def send(self, message: EmailMessage) -> None:
        try:
            token = self.credential.get_token(SCOPE).token
        except ClientAuthenticationError as exc:
            raise TemporaryDeliveryError(f"Could not get a Graph token: {type(exc).__name__}") from None
        payload: dict[str, Any] = {
            "message": {
                "subject": message.subject,
                "body": {"contentType": "HTML", "content": message.html()},
                "toRecipients": [{"emailAddress": {"address": message.to}}],
                "internetMessageHeaders": [{"name": "X-Fortunex-Notification", "value": message.reference}],
            },
            "saveToSentItems": False,
        }
        try:
            response = self.session.post(
                f"{GRAPH}/users/{requests.utils.quote(self.mailbox)}/sendMail",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
                timeout=TIMEOUT,
            )
        except requests.RequestException as exc:
            raise TemporaryDeliveryError(f"Graph not reachable: {type(exc).__name__}") from None

        if response.status_code == 202:
            return
        detail = _graph_error(response)
        if response.status_code == 429 or response.status_code >= 500:
            raise TemporaryDeliveryError(
                f"Graph HTTP {response.status_code}: {detail}", retry_after=_retry_after(response)
            )
        logger.error("Graph refused a notification e-mail: HTTP %s %s", response.status_code, detail)
        raise PermanentDeliveryError(f"Graph HTTP {response.status_code}: {detail}")


def _graph_error(response: requests.Response) -> str:
    try:
        error = response.json().get("error", {})
        return f"{error.get('code', '')} {error.get('message', '')}".strip()[:200] or "no detail"
    except ValueError:
        return "no detail"


def _retry_after(response: requests.Response) -> timedelta | None:
    value = response.headers.get("Retry-After", "")
    return timedelta(seconds=int(value)) if value.isdigit() else None

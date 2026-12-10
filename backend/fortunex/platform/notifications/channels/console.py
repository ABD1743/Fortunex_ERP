"""Development sender: writes e-mails to the log instead of sending them."""

from __future__ import annotations

import logging

from fortunex.platform.notifications.channels.base import EmailMessage

logger = logging.getLogger("fortunex.notifications.email")


class ConsoleEmailSender:
    def send(self, message: EmailMessage) -> None:
        logger.info(
            "E-mail (not sent, console sender) to %s: %s",
            message.to,
            message.subject,
            extra={"email_to": message.to, "email_subject": message.subject, "email_text": message.text()},
        )

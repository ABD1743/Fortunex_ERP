"""Notifications from document intake: the uploader hears when a document needs them."""

from __future__ import annotations

from fortunex.platform.documents.events import DocumentVersionBlocked, DocumentVersionProcessed
from fortunex.platform.notifications.domain.rules import Category
from fortunex.platform.notifications.services import Message, notify
from fortunex.platform.notifications.types import NotificationType, register_type
from fortunex.shared_kernel.application.events import subscribe

NEEDS_REVIEW = "documents.needs_review"
BLOCKED = "documents.blocked"

TYPES = (
    NotificationType(
        NEEDS_REVIEW,
        Category.SYSTEM,
        "Document needs my review",
        "A document I uploaded could not be typed with confidence, or may be a duplicate.",
    ),
    NotificationType(
        BLOCKED,
        Category.SYSTEM,
        "Document refused",
        "A document I uploaded contained malware or could not be processed.",
        email_default=True,
        email_mandatory=True,
    ),
)


def _link(event: DocumentVersionProcessed | DocumentVersionBlocked) -> str:
    return f"/documents/{event.document_id}"


def on_processed(event: DocumentVersionProcessed) -> None:
    if not event.needs_review or event.uploaded_by_id is None:
        return
    duplicate = event.possible_duplicate_of_id is not None
    notify(
        Message(
            type_code=NEEDS_REVIEW,
            recipient_ids=(event.uploaded_by_id,),
            title=f"{'Possible duplicate' if duplicate else 'Choose the type'}: {event.title}",
            body=(
                "It may be a duplicate of a document already received. Check it before using it."
                if duplicate
                else "The document type could not be recognised with confidence. Open it and choose the type."
            ),
            link=_link(event),
            dedupe_key=f"document-version:{event.version_id}:review",
            company_id=event.company_id,
            subject_type="core.document",
            subject_id=event.document_id,
        )
    )


def on_blocked(event: DocumentVersionBlocked) -> None:
    if event.uploaded_by_id is None:
        return
    notify(
        Message(
            type_code=BLOCKED,
            recipient_ids=(event.uploaded_by_id,),
            title=f"{'Malware found' if event.infected else 'Could not process'}: {event.title}",
            body=(
                "The file contains malware. It is kept locked and nobody can open it. "
                "Tell IT where it came from."
                if event.infected
                else f"{event.reason}\n\nOpen the processing queue to try again, or upload the file again."
            ),
            link=_link(event),
            dedupe_key=f"document-version:{event.version_id}:blocked",
            company_id=event.company_id,
            subject_type="core.document",
            subject_id=event.document_id,
        )
    )


def install() -> None:
    for kind in TYPES:
        register_type(kind)
    subscribe(DocumentVersionProcessed, on_processed)
    subscribe(DocumentVersionBlocked, on_blocked)

"""Events published by document intake (AI Platform Core and the notification subscriber listen)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fortunex.shared_kernel.application.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class DocumentVersionEvent(DomainEvent):
    company_id: UUID
    document_id: UUID
    version_id: UUID
    version_no: int
    title: str
    uploaded_by_id: UUID | None


@dataclass(frozen=True, kw_only=True)
class DocumentVersionProcessed(DocumentVersionEvent):
    """A version was scanned clean, read and classified. ``doc_type`` is empty when a person must
    choose it (``needs_review``). AI Platform Core starts extraction from this event."""

    doc_type: str
    confidence: float
    needs_review: bool
    possible_duplicate_of_id: UUID | None


@dataclass(frozen=True, kw_only=True)
class DocumentVersionBlocked(DocumentVersionEvent):
    """A version can never be used: malware was found, or processing failed for good."""

    reason: str
    infected: bool


@dataclass(frozen=True, kw_only=True)
class DocumentTeamChanged(DomainEvent):
    """A person gave the document to a team, or to another one. What was read from it follows."""

    company_id: UUID
    document_id: UUID
    old_team_id: UUID | None
    new_team_id: UUID | None


@dataclass(frozen=True, kw_only=True)
class DocumentTypeConfirmed(DomainEvent):
    """A person chose or confirmed the type of a document (its current version can be read now).
    AI Platform Core queues extraction for it."""

    company_id: UUID
    document_id: UUID
    version_id: UUID
    doc_type: str

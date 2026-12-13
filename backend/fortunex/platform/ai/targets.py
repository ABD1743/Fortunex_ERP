"""Draft targets: how a business module saves an approved draft (ERP save, AI-native §3.1 ⑧–⑩).

A module registers one target per kind of record it can create from a draft, in its
``AppConfig.ready()``. ``save`` runs **inside the transaction of the human approval decision** that
approved the draft, through the module's own service (its validation, numbering and rules), and
returns what it created. It must set the record's ``[AI]`` columns from the draft (``ai_generated``,
``ai_confidence`` = ``draft.confidence``, ``ai_reviewed_by`` = ``draft.submitted_by_id``,
``ai_reviewed_at`` = ``draft.submitted_at``, ``ai_draft_id`` = ``draft.pk``). Raising aborts the
decision: the approver sees the error and nothing is saved.
"""

from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

if TYPE_CHECKING:
    from fortunex.platform.ai.models import Draft


@dataclass(frozen=True, slots=True)
class SavedRecord:
    subject_id: UUID
    ref: str
    path: str = ""  # web path of the record, e.g. /merchandising/sale-orders/<id>


class DraftTarget(Protocol):
    doc_types: tuple[str, ...]
    subject_type: str  # e.g. "mer.sale_order"
    approval_doc_type: str  # the SOP approval policy that governs it, e.g. "SALE_ORDER"
    label: str  # "Sale Order"

    def save(self, draft: Draft, payload: dict[str, Any]) -> SavedRecord: ...


_targets: dict[str, DraftTarget] = {}
_lock = RLock()


def register_draft_target(target: DraftTarget) -> None:
    with _lock:
        for doc_type in target.doc_types:
            existing = _targets.get(doc_type)
            if existing is not None and existing is not target:
                raise ValueError(f"{doc_type} drafts already save into {existing.subject_type}")
            _targets[doc_type] = target


def unregister_draft_target(target: DraftTarget) -> None:
    with _lock:
        for doc_type in target.doc_types:
            if _targets.get(doc_type) is target:
                del _targets[doc_type]


def target_for(doc_type: str) -> DraftTarget | None:
    with _lock:
        return _targets.get(doc_type)

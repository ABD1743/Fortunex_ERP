"""AI Platform Core domain: statuses, levels and their transitions (framework-free)."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum

from fortunex.shared_kernel.domain.errors import InvalidStateTransition

SUBJECT_TYPE = "ai.draft"  # approval-engine subject of every draft
MAX_ATTEMPTS = 4
LEASE = timedelta(minutes=10)
MAX_REASON = 500
DEFAULT_GREEN = 90
DEFAULT_AMBER = 60


def retry_delay(attempts: int) -> timedelta:
    """1, 5, 25 minutes …: a model or storage outage is waited out, not hammered."""
    return timedelta(minutes=5 ** max(attempts - 1, 0))


class RunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"  # drafts generated (possibly none: see the run's checks)
    NO_READER = "NO_READER"  # no fixed reader and the AI could not be used: manual entry
    SKIPPED = "SKIPPED"  # automation off for this company or type, or nothing to extract
    FAILED = "FAILED"  # retries exhausted


OPEN_RUN_STATUSES = frozenset({RunStatus.QUEUED, RunStatus.RUNNING})


class Engine(StrEnum):
    FIXED_READER = "FIXED_READER"
    AI_MODEL = "AI_MODEL"


class TypeSource(StrEnum):
    USER = "USER"
    RULES = "RULES"
    LAYOUT = "LAYOUT"
    AI = "AI"


class DraftStatus(StrEnum):
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    SAVED = "SAVED"
    REJECTED = "REJECTED"
    SUPERSEDED = "SUPERSEDED"


FINAL_DRAFT_STATUSES = frozenset({DraftStatus.SAVED, DraftStatus.REJECTED, DraftStatus.SUPERSEDED})
#: A draft that is on its way into the ERP, or already there: its order is taken.
COMMITTED_DRAFT_STATUSES = frozenset({DraftStatus.PENDING_APPROVAL, DraftStatus.SAVED})
OPEN_DRAFT_STATUSES = frozenset({DraftStatus.READY_FOR_REVIEW, DraftStatus.PENDING_APPROVAL})

_DRAFT_TRANSITIONS: dict[DraftStatus, frozenset[DraftStatus]] = {
    DraftStatus.READY_FOR_REVIEW: frozenset(
        {DraftStatus.PENDING_APPROVAL, DraftStatus.REJECTED, DraftStatus.SUPERSEDED}
    ),
    DraftStatus.PENDING_APPROVAL: frozenset(
        {DraftStatus.SAVED, DraftStatus.REJECTED, DraftStatus.READY_FOR_REVIEW, DraftStatus.SUPERSEDED}
    ),
}


def check_draft_transition(current: DraftStatus, target: DraftStatus) -> None:
    if target not in _DRAFT_TRANSITIONS.get(current, frozenset()):
        raise InvalidStateTransition(
            f"A draft that is {current.value.replace('_', ' ').lower()} cannot become "
            f"{target.value.replace('_', ' ').lower()}."
        )


class Band(StrEnum):
    GREEN = "GREEN"
    AMBER = "AMBER"
    RED = "RED"


class AutonomyLevel(StrEnum):
    """Only L0 (off) and L2 (draft for review) exist. L1 (field suggestions in module forms) comes
    with the module forms; L3 (auto-post) is not offered: AI never commits (ADR-0002)."""

    L0 = "L0"
    L2 = "L2"


class PromptStatus(StrEnum):
    DRAFT = "DRAFT"
    TESTING = "TESTING"
    APPROVED = "APPROVED"
    RETIRED = "RETIRED"


class InvocationOutcome(StrEnum):
    OK = "OK"
    ERROR = "ERROR"  # the provider failed or refused
    INVALID_OUTPUT = "INVALID_OUTPUT"  # the answer did not match the schema: discarded


class ChangeOp(StrEnum):
    REPLACE = "replace"
    ADD_LINE = "add_line"
    REMOVE_LINE = "remove_line"
    CONFIRM = "confirm"  # a person checked the value against the document and it is right

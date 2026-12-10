"""Business documents that can be approved register a handler for their subject type.

A module registers in its ``AppConfig.ready()``::

    register_subject_handler("mer.sale_order", SaleOrderApprovalHandler())

The engine refuses submissions for unregistered subject types, and calls the handler when a
request reaches its outcome, inside the same transaction, so the document's status and the
approval result can never disagree.
"""

from __future__ import annotations

from threading import RLock
from typing import TYPE_CHECKING, Protocol

from fortunex.platform.approvals.domain.rules import SUBJECT_TYPE
from fortunex.shared_kernel.domain.errors import ValidationFailed

if TYPE_CHECKING:
    from fortunex.platform.approvals.models import ApprovalRequest


class ApprovalSubjectHandler(Protocol):
    def on_approval_completed(self, request: ApprovalRequest) -> None:
        """Called once, when ``request.status`` becomes APPROVED, REJECTED, RETURNED or CANCELLED.

        Raising rolls the decision back; the approver then sees the error.
        """


class UnknownSubjectType(ValidationFailed):
    code = "approval_subject_unknown"
    default_message = "This kind of document cannot be sent for approval."


_handlers: dict[str, ApprovalSubjectHandler] = {}
_lock = RLock()


def register_subject_handler(subject_type: str, handler: ApprovalSubjectHandler) -> None:
    if not SUBJECT_TYPE.match(subject_type):
        raise ValueError(f"Subject type must look like 'module.document', got {subject_type!r}")
    with _lock:
        existing = _handlers.get(subject_type)
        if existing is not None and existing is not handler:
            raise ValueError(f"A handler for {subject_type!r} is already registered.")
        _handlers[subject_type] = handler


def unregister_subject_handler(subject_type: str) -> None:
    with _lock:
        _handlers.pop(subject_type, None)


def get_subject_handler(subject_type: str) -> ApprovalSubjectHandler:
    with _lock:
        handler = _handlers.get(subject_type)
    if handler is None:
        raise UnknownSubjectType(details={"subject_type": [f"'{subject_type}' is not registered."]})
    return handler


def is_registered(subject_type: str) -> bool:
    with _lock:
        return subject_type in _handlers

"""Records documents can be attached to. The owning module registers its subject type::

    register_subject("mer.sale_order", "Sale order", can_attach=lambda sale_order_id: …)

``can_attach`` returns True when the record exists and the current user may add documents to it;
the record's company must be the active company. Unregistered types are refused.

``can_view`` returns True when the current user may see the record: its documents can be opened with
it. Without one, seeing the documents needs the right to add to them.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock
from uuid import UUID

from fortunex.shared_kernel.domain.errors import ValidationFailed

SUBJECT_TYPE = re.compile(r"^[a-z][a-z0-9_]{1,19}\.[a-z][a-z0-9_]{1,39}$")


class UnknownSubject(ValidationFailed):
    code = "document_subject_unknown"
    default_message = "Documents cannot be attached to this kind of record."


@dataclass(frozen=True, slots=True)
class SubjectType:
    code: str
    label: str
    can_attach: Callable[[UUID], bool]
    can_view: Callable[[UUID], bool]


_registry: dict[str, SubjectType] = {}
_lock = RLock()


def register_subject(
    code: str,
    label: str,
    can_attach: Callable[[UUID], bool],
    can_view: Callable[[UUID], bool] | None = None,
) -> None:
    if not SUBJECT_TYPE.match(code):
        raise ValueError(f"Subject type must look like 'module.record', got {code!r}")
    with _lock:
        existing = _registry.get(code)
        if existing is not None and existing.can_attach is not can_attach:
            raise ValueError(f"Subject type {code!r} is already registered.")
        _registry[code] = SubjectType(code, label, can_attach, can_view or can_attach)


def unregister_subject(code: str) -> None:
    with _lock:
        _registry.pop(code, None)


def can_view_subject(code: str, subject_id: UUID) -> bool:
    with _lock:
        subject = _registry.get(code)
    return subject is not None and subject.can_view(subject_id)


def get_subject(code: str) -> SubjectType:
    with _lock:
        subject = _registry.get(code)
    if subject is None:
        raise UnknownSubject(details={"subject_type": [f"'{code}' is not registered."]})
    return subject

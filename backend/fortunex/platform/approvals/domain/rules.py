"""Statuses, transitions and policy conditions of the SOP approval engine (design §7.8)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

ROLE_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,29}$")
DOC_TYPE_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,29}$")
SUBJECT_TYPE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
ATTRIBUTE_KEY = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
MAX_STEPS = 10
MAX_BUSINESS_DAYS = 30
#: Request attribute naming the person who gains from the approval. They never decide it.
BENEFICIARY_ATTRIBUTE = "beneficiary_user_id"


class RequestStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED = "RETURNED"  # back to the maker for correction; a resubmission is a new request
    CANCELLED = "CANCELLED"

    @property
    def is_final(self) -> bool:
        return self is not RequestStatus.PENDING


class StepStatus(StrEnum):
    WAITING = "WAITING"  # a later step; not yet active
    PENDING = "PENDING"  # active, waiting for a decision
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED = "RETURNED"
    CANCELLED = "CANCELLED"


class ApproverType(StrEnum):
    ROLE = "ROLE"
    USER = "USER"


class ApproverScope(StrEnum):
    BUSINESS_TEAM = "BUSINESS_TEAM"  # holders of the role in the document's business team
    COMPANY = "COMPANY"  # holders of the role in the request's company
    GROUP = "GROUP"  # holders of the role anywhere in the tenant group


class ApproverSource(StrEnum):
    ASSIGNED = "ASSIGNED"
    ESCALATION = "ESCALATION"
    DELEGATION = "DELEGATION"  # stands in for an approver who is away


class Decision(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    RETURN = "RETURN"


class ActionType(StrEnum):
    SUBMITTED = "SUBMITTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RETURNED = "RETURNED"
    CANCELLED = "CANCELLED"
    REMINDED = "REMINDED"
    ESCALATED = "ESCALATED"
    ESCALATION_FAILED = "ESCALATION_FAILED"
    APPROVERS_CHANGED = "APPROVERS_CHANGED"  # roles, teams or stand-ins changed while waiting


DECISION_STEP_STATUS: Mapping[Decision, StepStatus] = {
    Decision.APPROVE: StepStatus.APPROVED,
    Decision.REJECT: StepStatus.REJECTED,
    Decision.RETURN: StepStatus.RETURNED,
}
DECISION_ACTION: Mapping[Decision, ActionType] = {
    Decision.APPROVE: ActionType.APPROVED,
    Decision.REJECT: ActionType.REJECTED,
    Decision.RETURN: ActionType.RETURNED,
}
#: Decisions that end the whole request at once, whatever step it is on.
TERMINAL_DECISIONS: Mapping[Decision, RequestStatus] = {
    Decision.REJECT: RequestStatus.REJECTED,
    Decision.RETURN: RequestStatus.RETURNED,
}
#: Decisions that must carry a reason the maker can act on.
COMMENT_REQUIRED = frozenset({Decision.REJECT, Decision.RETURN})

_SCALAR = (str, int, bool)


def condition_errors(condition: Any) -> list[str]:
    """Validate a policy condition: a flat object of attribute → scalar or non-empty scalar list."""
    if not isinstance(condition, Mapping):
        return ["Condition must be an object of attribute → value."]
    errors: list[str] = []
    for key, value in condition.items():
        if not isinstance(key, str) or not ATTRIBUTE_KEY.match(key):
            errors.append(f"Invalid attribute name {key!r}: use lower_snake_case.")
            continue
        values = value if isinstance(value, list) else [value]
        if not values or not all(isinstance(v, _SCALAR) for v in values):
            errors.append(f"'{key}' must be a text, number or true/false value, or a list of them.")
    return errors


def condition_matches(condition: Mapping[str, Any], attributes: Mapping[str, Any]) -> bool:
    """Every condition key must be present in ``attributes`` and equal (or be one of) its value.

    Text values compare case-insensitively, so ``{"order_type": "CMPT"}`` matches ``"cmpt"``.
    """
    for key, expected in condition.items():
        if key not in attributes:
            return False
        options = expected if isinstance(expected, list) else [expected]
        actual = _norm(attributes[key])
        if not any(_norm(option) == actual for option in options):
            return False
    return True


def _norm(value: Any) -> Any:
    return value.strip().upper() if isinstance(value, str) else value


def attributes_errors(attributes: Any) -> list[str]:
    """Request attributes: flat object with lower_snake_case keys and JSON scalar values."""
    if not isinstance(attributes, Mapping):
        return ["Attributes must be an object."]
    errors = []
    for key, value in attributes.items():
        if not isinstance(key, str) or not ATTRIBUTE_KEY.match(key):
            errors.append(f"Invalid attribute name {key!r}.")
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            errors.append(f"Attribute '{key}' must be a scalar value.")
    return errors

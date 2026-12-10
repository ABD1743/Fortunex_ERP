"""Domain error hierarchy.

Application and domain code raise these framework-free errors. The API layer translates them
into RFC 9457 problem responses (see shared_kernel.api.exceptions), so business code never
deals with HTTP status codes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence


class DomainError(Exception):
    """Base class. ``code`` is a stable, machine-readable identifier clients may switch on."""

    code: str = "domain_error"
    default_message: str = "The request could not be completed."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        details: Mapping[str, Sequence[str]] | None = None,
    ) -> None:
        self.message = message or self.default_message
        if code:
            self.code = code
        self.details: dict[str, list[str]] = {k: list(v) for k, v in (details or {}).items()}
        super().__init__(self.message)


class ValidationFailed(DomainError):
    """Input is malformed or violates a field-level rule."""

    code = "validation_failed"
    default_message = "One or more fields are invalid."


class BusinessRuleViolation(DomainError):
    """A valid request that breaks a business rule (e.g. SC qty above the delivery qty)."""

    code = "business_rule_violation"
    default_message = "The operation breaks a business rule."


class NotFound(DomainError):
    code = "not_found"
    default_message = "The requested record does not exist or is not visible to you."


class AccessDenied(DomainError):
    code = "access_denied"
    default_message = "You do not have permission to perform this action."


class AuthenticationRequired(DomainError):
    code = "authentication_required"
    default_message = "Sign-in is required."


class ConcurrencyConflict(DomainError):
    """Optimistic-lock failure: someone else changed the record since it was read."""

    code = "concurrency_conflict"
    default_message = "This record was changed by someone else. Reload it and try again."


class InvalidStateTransition(DomainError):
    code = "invalid_state_transition"
    default_message = "The document is not in a state that allows this action."

"""Translate every error into an RFC 9457 ``application/problem+json`` response.

Clients (web, mobile, integrations) get one error shape everywhere:

    {
      "type": "https://errors.fortunex.erp/validation_failed",
      "title": "One or more fields are invalid.",
      "status": 400,
      "code": "validation_failed",
      "detail": "...",
      "errors": {"field": ["message"]},
      "correlation_id": "..."
    }

Unexpected exceptions are logged with the correlation id and returned as a generic 500, so
internal details never reach the client.
"""

from __future__ import annotations

import logging
from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions as drf
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_default_handler

from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain import errors as de

logger = logging.getLogger("fortunex.api")

ERROR_TYPE_BASE = "https://errors.fortunex.erp/"
PROBLEM_CONTENT_TYPE = "application/problem+json"

_DOMAIN_STATUS: list[tuple[type[de.DomainError], int]] = [
    (de.ValidationFailed, 400),
    (de.AuthenticationRequired, 401),
    (de.AccessDenied, 403),
    (de.NotFound, 404),
    (de.ConcurrencyConflict, 409),
    (de.InvalidStateTransition, 409),
    (de.BusinessRuleViolation, 422),
    (de.DomainError, 400),
]


def _correlation_id() -> str | None:
    ctx = current_context()
    return ctx.correlation_id if ctx else None


def problem(
    status: int, code: str, title: str, detail: str | None = None, errors: dict[str, Any] | None = None
) -> Response:
    body: dict[str, Any] = {
        "type": ERROR_TYPE_BASE + code,
        "title": title,
        "status": status,
        "code": code,
    }
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    cid = _correlation_id()
    if cid:
        body["correlation_id"] = cid
    return Response(body, status=status, content_type=PROBLEM_CONTENT_TYPE)


def _flatten_drf_detail(detail: Any) -> dict[str, list[str]]:
    if isinstance(detail, dict):
        out: dict[str, list[str]] = {}
        for key, value in detail.items():
            if isinstance(value, list):
                out[str(key)] = [str(v) for v in value]
            else:
                out[str(key)] = [str(value)]
        return out
    if isinstance(detail, list):
        return {"non_field_errors": [str(v) for v in detail]}
    return {}


def problem_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, de.DomainError):
        status = next(code for cls, code in _DOMAIN_STATUS if isinstance(exc, cls))
        return problem(status, exc.code, exc.message, errors=exc.details or None)

    if isinstance(exc, Http404):
        exc = drf.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = drf.PermissionDenied()

    if isinstance(exc, drf.APIException):
        response = drf_default_handler(exc, context)
        status = response.status_code if response is not None else exc.status_code
        if isinstance(exc, drf.ValidationError):
            out = problem(
                status,
                "validation_failed",
                "One or more fields are invalid.",
                errors=_flatten_drf_detail(exc.detail),
            )
        else:
            codes = exc.get_codes()
            code = codes if isinstance(codes, str) else exc.default_code
            out = problem(
                status, str(code), str(exc.detail) if isinstance(exc.detail, str) else str(exc.default_detail)
            )
        if response is not None:
            for header in ("WWW-Authenticate", "Retry-After"):
                if header in response:
                    out[header] = response[header]
        return out

    logger.exception("Unhandled API error", extra={"view": str(context.get("view"))})
    return problem(
        500, "internal_error", "An unexpected error occurred. Quote the correlation id to support."
    )

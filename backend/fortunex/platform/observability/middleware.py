"""Correlation id for every request: accepted from X-Request-ID (if well-formed) or generated,
echoed back in the response and attached to logs, audit rows and error bodies."""

from __future__ import annotations

import re
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from fortunex.shared_kernel.domain.ids import new_id

HEADER = "HTTP_X_REQUEST_ID"
RESPONSE_HEADER = "X-Request-ID"
_VALID = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")


class CorrelationIdMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        incoming = request.META.get(HEADER, "")
        correlation_id = incoming if _VALID.match(incoming) else str(new_id())
        request.correlation_id = correlation_id  # type: ignore[attr-defined]
        response = self.get_response(request)
        response[RESPONSE_HEADER] = correlation_id
        return response

"""Authenticate the caller and run the whole request inside one tenant-scoped transaction.

Flow per request:

1. open ``transaction.atomic()``;
2. validate the bearer token (if any) and load the provisioned user;
3. resolve accessible companies and the active company (``X-Company-Id`` header);
4. ``set_config('app.*', …, true)`` so PostgreSQL row-level security applies;
5. run the view with the RequestContext bound;
6. commit (or roll back on error). The local settings vanish with the transaction.

Authentication failures are not answered here; they are attached to the request and raised by
the DRF authentication class, so every API error uses the same problem+json format. Endpoints
that allow anonymous access (health checks) simply run with an empty context, under which RLS
returns no business rows.
"""

from __future__ import annotations

from collections.abc import Callable

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest, HttpResponse

from fortunex.platform.identity import services
from fortunex.platform.identity.infrastructure.entra import InvalidToken
from fortunex.platform.tenancy.db import apply_rls_context
from fortunex.shared_kernel.application.context import RequestContext, use_context
from fortunex.shared_kernel.domain.errors import DomainError

ANONYMOUS_PATH_PREFIXES = ("/health/",)


def _client_ip(request: HttpRequest) -> str | None:
    # Azure Front Door / Container Apps put the client first in X-Forwarded-For.
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR")


class RequestContextMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response
        self.company_header: str = settings.FORTUNEX["COMPANY_HEADER"]

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request.fx_user = None  # type: ignore[attr-defined]
        request.fx_auth_error = None  # type: ignore[attr-defined]
        base = RequestContext(
            correlation_id=getattr(request, "correlation_id", "") or "",
            ip_address=_client_ip(request),
            user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:300] or None,
        )

        if request.path.startswith(ANONYMOUS_PATH_PREFIXES):
            with use_context(base):
                return self.get_response(request)

        with transaction.atomic():
            ctx = self._authenticate(request, base)
            if ctx is base:
                apply_rls_context(base)
            with use_context(ctx):
                return self.get_response(request)

    def _authenticate(self, request: HttpRequest, base: RequestContext) -> RequestContext:
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if not header:
            return base
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            request.fx_auth_error = InvalidToken("Use 'Authorization: Bearer <token>'.")  # type: ignore[attr-defined]
            return base
        sid = transaction.savepoint()
        try:
            identity = services.get_token_validator().validate(token.strip())
            user = services.find_user(identity)
            requested = services.parse_company_header(request.META.get(self.company_header))
            ctx = services.build_context(user, base, requested)
        except DomainError as exc:
            transaction.savepoint_rollback(sid)
            request.fx_auth_error = exc  # type: ignore[attr-defined]
            return base  # empty scope is re-applied by the caller
        transaction.savepoint_commit(sid)
        request.fx_user = user  # type: ignore[attr-defined]
        return ctx

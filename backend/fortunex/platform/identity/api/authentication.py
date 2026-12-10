"""DRF authentication backed by RequestContextMiddleware.

The middleware has already validated the token and loaded the user. This class only exposes
the result to DRF and turns authentication failures into 401 responses with a
``WWW-Authenticate: Bearer`` challenge (RFC 6750).
"""

from __future__ import annotations

from typing import Any

from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication
from rest_framework.request import Request

from fortunex.shared_kernel.domain.errors import AuthenticationRequired


class BearerAuthenticationFailed(exceptions.AuthenticationFailed):
    pass


class RequestContextAuthentication(BaseAuthentication):
    def authenticate(self, request: Request) -> tuple[Any, None] | None:
        django_request = request._request
        error = getattr(django_request, "fx_auth_error", None)
        if error is not None:
            if isinstance(error, AuthenticationRequired):
                raise BearerAuthenticationFailed(detail=error.message, code=error.code)
            raise error  # AccessDenied / ValidationFailed → mapped by the problem handler
        user = getattr(django_request, "fx_user", None)
        if user is None:
            return None
        return (user, None)

    def authenticate_header(self, request: Request) -> str:
        return 'Bearer realm="fortunex-erp"'

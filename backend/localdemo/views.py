"""The local sign-in: who can sign in, their token, and the key the API checks it with."""

from __future__ import annotations

import json
from functools import lru_cache

from django.conf import settings
from django.http import HttpRequest, HttpResponseForbidden, JsonResponse
from django.http.response import HttpResponseBase
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from localdemo import config
from localdemo.guard import is_loopback
from localdemo.issuer import LocalIssuer
from localdemo.people import BY_EMAIL, PEOPLE


@lru_cache(maxsize=1)
def issuer() -> LocalIssuer:
    return LocalIssuer(
        config.DIR / "issuer-key.pem",
        issuer=f"{settings.ENTRA_AUTHORITY_HOST}/{settings.ENTRA_TENANT_ID}/v2.0",
        tenant_id=settings.ENTRA_TENANT_ID,
        audience=settings.ENTRA_API_AUDIENCES[0],
        scope=settings.ENTRA_REQUIRED_SCOPE,
    )


def _refused(request: HttpRequest) -> HttpResponseBase | None:
    if is_loopback(request.META.get("REMOTE_ADDR")):
        return None
    return HttpResponseForbidden("The local demo answers this computer only.")


@never_cache
@require_GET
def jwks(request: HttpRequest, tenant: str) -> HttpResponseBase:
    if refused := _refused(request):
        return refused
    return JsonResponse(issuer().jwks())


@never_cache
@require_GET
def people(request: HttpRequest) -> HttpResponseBase:
    if refused := _refused(request):
        return refused
    rows = [{"email": p.email, "name": p.name, "job_title": p.job_title} for p in PEOPLE]
    return JsonResponse({"people": rows})


@never_cache
@require_POST
def token(request: HttpRequest) -> HttpResponseBase:
    if refused := _refused(request):
        return refused
    # A JSON body makes a page of another site ask first (CORS preflight), and nobody answers it.
    if request.content_type != "application/json":
        return JsonResponse({"title": "Send JSON."}, status=415)
    try:
        email = json.loads(request.body).get("email")
    except (ValueError, AttributeError):
        email = None
    person = BY_EMAIL.get(email) if isinstance(email, str) else None
    if person is None:
        return JsonResponse({"title": "Only the demo people can sign in here."}, status=403)
    access_token, expires_at = issuer().token(person)
    return JsonResponse({"access_token": access_token, "expires_at": expires_at})

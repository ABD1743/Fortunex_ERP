"""Turn a validated Entra identity into a Fortunex user and request context."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import timedelta
from functools import lru_cache
from uuid import UUID

from django.conf import settings
from django.utils import timezone

from fortunex.platform.identity.infrastructure.entra import EntraIdentity, EntraTokenValidator
from fortunex.platform.identity.models import User, UserCompanyAccess
from fortunex.platform.identity.password_sign_in import TOKEN_PREFIX, AccountDisabled, user_of_session
from fortunex.platform.tenancy.db import apply_rls_context
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import RequestContext
from fortunex.shared_kernel.domain.errors import AccessDenied, ValidationFailed

LAST_SEEN_RESOLUTION = timedelta(minutes=15)


class UserNotProvisioned(AccessDenied):
    code = "user_not_provisioned"
    default_message = "Your account is not set up in Fortunex ERP. Ask the ERP administrator for access."


class CompanyNotAccessible(AccessDenied):
    code = "company_not_accessible"
    default_message = "You do not have access to the selected company."


@lru_cache(maxsize=1)
def get_token_validator() -> EntraTokenValidator:
    return EntraTokenValidator(
        tenant_id=settings.ENTRA_TENANT_ID,
        audiences=settings.ENTRA_API_AUDIENCES,
        required_scope=settings.ENTRA_REQUIRED_SCOPE,
        authority_host=settings.ENTRA_AUTHORITY_HOST,
        jwks_cache_seconds=settings.ENTRA_JWKS_CACHE_SECONDS,
    )


def find_user(identity: EntraIdentity) -> User:
    """Look up the provisioned user by Entra object id (first sign-in links by e-mail once)."""
    user = User.objects.filter(entra_object_id=identity.object_id).first()
    if user is None and identity.email:
        user = User.objects.filter(email=identity.email, entra_object_id__isnull=True).first()
        if user is not None:
            # First sign-in: bind the account to the immutable Entra object id.
            User.objects.filter(pk=user.pk).update(entra_object_id=identity.object_id)
            user.entra_object_id = identity.object_id
    if user is None:
        raise UserNotProvisioned()
    if not user.is_active:
        raise AccountDisabled()
    return user


def user_of_token(token: str) -> User:
    """The person behind a bearer token: one of our own sessions, or one from Microsoft."""
    if token.startswith(TOKEN_PREFIX):
        return user_of_session(token)
    return find_user(get_token_validator().validate(token))


def parse_company_header(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(raw.strip())
    except ValueError as exc:
        raise ValidationFailed(
            "X-Company-Id must be a UUID.", details={"X-Company-Id": ["Invalid UUID."]}
        ) from exc


def give_companies(user: User, companies: Iterable[Company], default: Company) -> None:
    """Let the person enter these companies, ``default`` first. Row by row, so that every change of
    access is in the audit log. Companies they already have are kept."""
    held = {row.company_id: row for row in UserCompanyAccess.objects.filter(user=user)}
    for row in held.values():  # one default per person: the old one goes before the new one comes
        if row.is_default and row.company_id != default.pk:
            row.is_default = False
            row.save(update_fields=["is_default"])
    for company in companies:
        is_default = company.pk == default.pk
        existing = held.get(company.pk)
        if existing is None:
            UserCompanyAccess.objects.create(user=user, company=company, is_default=is_default)
        elif existing.is_default != is_default:
            existing.is_default = is_default
            existing.save(update_fields=["is_default"])


def build_context(user: User, base: RequestContext, requested_company: UUID | None) -> RequestContext:
    """Resolve the companies the user can access today. Must run inside the request transaction."""
    # Group-only context first: core.company is protected by group-level RLS.
    group_ctx = replace(base, user_id=user.pk, group_id=user.group_id)
    apply_rls_context(group_ctx)

    today = timezone.localdate()
    rows = list(
        UserCompanyAccess.objects.filter(user=user, company__is_active=True, valid_from__lte=today)
        .exclude(valid_to__lt=today)
        .values_list("company_id", "is_default")
        .order_by("company__code")
    )
    company_ids = tuple(cid for cid, _ in rows)
    active: UUID | None
    if requested_company is not None:
        if requested_company not in company_ids:
            raise CompanyNotAccessible()
        active = requested_company
    else:
        active = next(
            (cid for cid, is_default in rows if is_default), company_ids[0] if company_ids else None
        )

    ctx = replace(group_ctx, company_ids=company_ids, active_company_id=active)
    apply_rls_context(ctx)

    now = timezone.now()
    if user.last_seen_at is None or now - user.last_seen_at > LAST_SEEN_RESOLUTION:
        User.objects.filter(pk=user.pk).update(last_seen_at=now)  # technical field, not audited
    return ctx

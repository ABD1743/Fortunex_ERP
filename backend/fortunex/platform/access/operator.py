"""What the owner commands ``grant_role`` and ``revoke_role`` share."""

from __future__ import annotations

from uuid import UUID, uuid4

from django.core.management.base import CommandError

from fortunex.platform.access.domain.standard import MANAGEMENT, SYSTEM_ADMIN
from fortunex.platform.access.notifications import EMERGENCY_GRANT
from fortunex.platform.access.selectors import grants_in_force
from fortunex.platform.identity.models import User
from fortunex.platform.notifications.services import Message, notify
from fortunex.platform.tenancy.models import TenantGroup
from fortunex.shared_kernel.application.context import RequestContext
from fortunex.shared_kernel.domain.errors import DomainError

#: The two roles a new system needs before anyone can give or approve roles in the ERP.
FIRST_ROLES = frozenset({SYSTEM_ADMIN, MANAGEMENT})


def find_group(code: str) -> TenantGroup:
    tenant = TenantGroup.objects.filter(code=code).first()
    if tenant is None:
        raise CommandError(f"Tenant group {code} does not exist. Run bootstrap_group first.")
    return tenant


def find_user(tenant: TenantGroup, email: str) -> User:
    user = User.objects.filter(group=tenant, email=email.strip().lower()).first()
    if user is None:
        raise CommandError(f"No person with e-mail {email} in {tenant.code}. Run provision_user first.")
    return user


def operator_context(tenant: TenantGroup) -> RequestContext:
    return RequestContext(correlation_id=f"cli-{uuid4().hex[:12]}", group_id=tenant.pk, channel="system")


def explain(error: DomainError) -> str:
    return " ".join([error.message, *(line for lines in error.details.values() for line in lines)])


def tell_everyone(tenant: TenantGroup, grant_id: UUID, *, ended: bool, title: str, reason: str) -> None:
    """Every administrator and Management user hears about a change made outside the approval."""
    people = {g.user_id for role in FIRST_ROLES for g in grants_in_force(tenant.pk, role)}
    verb = "Ended" if ended else "Given"
    notify(
        Message(
            type_code=EMERGENCY_GRANT,
            recipient_ids=tuple(people),
            title=title,
            body=f"{verb} with the database login, outside the normal approval. Reason: {reason}",
            link="/notifications",
            dedupe_key=f"user-role:{grant_id}:{verb.lower()}",
            subject_type="adm.user_role",
            subject_id=grant_id,
        )
    )

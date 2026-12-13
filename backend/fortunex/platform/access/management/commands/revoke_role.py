"""End a role in an emergency, with the database owner's login. Everyone in charge is told.

Example::

    python manage.py revoke_role --email someone@fortunex.example --role MANAGEMENT
        --reason "Left the company today"
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fortunex.platform.access import operator as op
from fortunex.platform.access.models import UserRole
from fortunex.platform.access.services import LIVE, revoke_role
from fortunex.platform.audit import writer
from fortunex.platform.tenancy.db import apply_rls_context
from fortunex.shared_kernel.application.context import use_context
from fortunex.shared_kernel.domain.errors import DomainError


class Command(BaseCommand):
    help = "End every current assignment of a role for one person."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--role", required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--group", default="FORTUNEX")

    @transaction.atomic
    def handle(self, *args, email, role, reason, group, **options):
        tenant = op.find_group(group)
        user = op.find_user(tenant, email)
        code = role.strip().upper()
        ctx = op.operator_context(tenant)
        apply_rls_context(ctx)
        with use_context(ctx):
            held = UserRole.objects.filter(user=user, role__code=code, status__in=LIVE)
            ids = list(held.values_list("pk", flat=True))
            if not ids:
                raise CommandError(f"{user.email} does not hold {code}.")
            for grant_id in ids:
                try:
                    row = revoke_role(tenant.pk, grant_id, reason)
                except DomainError as exc:
                    raise CommandError(op.explain(exc)) from exc
                writer.record(
                    action="ROLE_BREAK_GLASS",
                    entity_type="access.userrole",
                    entity_id=str(row.pk),
                    changes={"user": str(user.pk), "role": code, "ended": row.revoke_reason},
                    company_id=row.company_id,
                    group_id=tenant.pk,
                )
                op.tell_everyone(
                    tenant,
                    row.pk,
                    ended=True,
                    title=f"Emergency: {code} ended for {user.display_name}",
                    reason=row.revoke_reason,
                )
        self.stdout.write(f"{code} ended for {user.email} ({len(ids)} assignment(s))")

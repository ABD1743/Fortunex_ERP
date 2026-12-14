"""Appoint the first System Administrator and the first Management user.

Example::

    python manage.py grant_role --email it.admin@fortunex.example --role SYSTEM_ADMIN
        --reason "First administrator"

Runs with the database owner's login, so only whoever deploys the ERP can use it. Without
``--break-glass`` it gives SYSTEM_ADMIN or MANAGEMENT only while nobody holds that role. Anything
else is an emergency: it needs ``--break-glass``, and every administrator and Management user is
told. The rules on conflicting roles always apply.
"""

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fortunex.platform.access import operator as op
from fortunex.platform.access.selectors import grants_in_force
from fortunex.platform.access.services import RoleGrant, grant_role, lock_group
from fortunex.platform.audit import writer
from fortunex.platform.tenancy.db import apply_rls_context
from fortunex.platform.tenancy.models import Company
from fortunex.shared_kernel.application.context import use_context
from fortunex.shared_kernel.domain.errors import DomainError


class Command(BaseCommand):
    help = "Give a role: the first administrator and Management user, or any role with --break-glass."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--role", required=True, help="e.g. SYSTEM_ADMIN")
        parser.add_argument("--reason", required=True, help="Kept with the role and in the audit trail")
        parser.add_argument("--company", help="Company code; leave out for all companies")
        parser.add_argument("--until", type=date.fromisoformat, help="Last day, YYYY-MM-DD")
        parser.add_argument("--group", default="FORTUNEX")
        parser.add_argument("--break-glass", action="store_true", help="Emergency: outside the approval")

    @transaction.atomic
    def handle(self, *args, email, role, reason, company, until, group, break_glass, **options):
        tenant = op.find_group(group)
        user = op.find_user(tenant, email)
        code = role.strip().upper()
        company_id = None
        if company:
            row = Company.objects.filter(group=tenant, code=company.strip().upper()).first()
            if row is None:
                raise CommandError(f"There is no company {company} in {tenant.code}.")
            company_id = row.pk

        ctx = op.operator_context(tenant)
        apply_rls_context(ctx)
        with use_context(ctx):
            lock_group(tenant.pk)  # two "first" appointments at the same moment
            first = code in op.FIRST_ROLES and not grants_in_force(tenant.pk, code).exists()
            if not first and not break_glass:
                raise CommandError(
                    f"This is not the first {code}, so it belongs in the ERP with its approval. "
                    "In an emergency repeat the command with --break-glass."
                )
            wanted = RoleGrant(user.pk, code, reason, company_id=company_id, valid_to=until)
            try:
                result = grant_role(tenant.pk, wanted)
            except DomainError as exc:
                raise CommandError(op.explain(exc)) from exc
            writer.record(
                action="ROLE_BOOTSTRAP" if first else "ROLE_BREAK_GLASS",
                entity_type="access.userrole",
                entity_id=str(result.grant.pk),
                changes={"user": str(user.pk), "role": code, "reason": result.grant.reason},
                company_id=company_id,
                group_id=tenant.pk,
            )
            if not first:
                op.tell_everyone(
                    tenant,
                    result.grant.pk,
                    ended=False,
                    title=f"Emergency: {code} given to {user.display_name}",
                    reason=result.grant.reason,
                )
        self.stdout.write(f"{code} given to {user.email} ({company or 'all companies'})")
        for rule in result.warnings:
            self.stdout.write(self.style.WARNING(f"check: also holds {rule.other(code)}. {rule.reason}"))

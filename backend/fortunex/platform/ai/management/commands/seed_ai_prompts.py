"""Create the built-in prompt versions (``fortunex.docintel.prompts``) for every tenant group.
Existing prompts and versions are kept; run at every deployment."""

from django.core.management.base import BaseCommand

from fortunex.platform.ai.prompts import seed_builtin_prompts
from fortunex.platform.tenancy.models import TenantGroup


class Command(BaseCommand):
    help = "Create missing built-in AI prompt versions for every tenant group."

    def handle(self, *args, **options):
        total = 0
        for group in TenantGroup.objects.all():
            total += seed_builtin_prompts(group.pk)
        self.stdout.write(f"created={total}")

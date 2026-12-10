"""Create or update the Fortunex tenant group, its selling entities and the Dhaka liaison office.

Idempotent: safe to run on every deployment. Values come from the business discovery
(docs/discovery/01-business-discovery.md §2). Run with the migrator database role.
Fiscal-year months marked "to confirm" there are seeded with April and must be confirmed
before the first financial document is posted.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from fortunex.platform.tenancy.models import Company, Location, LocationType, TenantGroup

GROUP = {"code": "FORTUNEX", "name": "Fortunex Group", "reporting_currency": "USD"}

# code, legal name, doc prefix, country, time zone, active
COMPANIES = [
    ("FX", "Fortunex Limited", "FL", "HK", "Asia/Hong_Kong", True),
    ("HL", "Hopelink Trading Limited", "HL", "HK", "Asia/Hong_Kong", True),
    ("RG", "R Group Limited", "RG", "HK", "Asia/Hong_Kong", True),
    ("IG", "Innovative Global Clothing Trading Co. LLC", "IG", "AE", "Asia/Dubai", True),
    ("DTL", "Dependencia Fabric & Textile Trading Co. LLC", "DTL", "AE", "Asia/Dubai", True),
    ("AR", "Arion Inc.", "AR", "US", "America/New_York", False),
    ("FUS", "Fortunex USA Corp.", "FUS", "US", "America/New_York", False),
]


class Command(BaseCommand):
    help = "Create/update the Fortunex tenant group, companies and the Dhaka liaison office."

    @transaction.atomic
    def handle(self, *args, **options):
        group, _ = TenantGroup.objects.update_or_create(code=GROUP["code"], defaults=GROUP)
        companies = {}
        for code, legal_name, prefix, country, tz, active in COMPANIES:
            company, created = Company.objects.get_or_create(
                group=group,
                code=code,
                defaults={
                    "legal_name": legal_name,
                    "doc_prefix": prefix,
                    "country_code": country,
                    "timezone": tz,
                    "functional_currency": "USD",
                    "fiscal_year_start_month": 4,
                    "is_active": active,
                },
            )
            companies[code] = company
            self.stdout.write(f"{'created' if created else 'exists '} company {code}")

        _, created = Location.objects.get_or_create(
            company=companies["FX"],
            code="DHK",
            defaults={
                "name": "Dhaka Liaison Office",
                "location_type": LocationType.LIAISON_OFFICE,
                "country_code": "BD",
                "timezone": "Asia/Dhaka",
                "weekend_days": [5, 6],
            },
        )
        self.stdout.write(f"{'created' if created else 'exists '} location DHK")

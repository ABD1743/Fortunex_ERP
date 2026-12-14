"""Create the SOP approval policies (ERP Entry SOP, Order Life Cycle R01–R05, R41, MGT-04).

Idempotent: a policy whose code already exists is left untouched (administrators may have
changed it), unless ``--reset`` is given. Run with the migrator database role.

All SOP approvals are due on the day of entry (Day 0) and escalate to Management the next
business day; Management steps escalate to nobody. Deadlines use the Dhaka liaison office
calendar (Fri–Sat weekend) when it exists.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fortunex.platform.approvals.models import ApprovalPolicy
from fortunex.platform.approvals.policies import PolicySpec, StepSpec, create_policy, update_policy
from fortunex.platform.tenancy.models import Location, TenantGroup

BH_MM = ("BUSINESS_HEAD", "MERCH_MANAGER")
MGMT = ("MANAGEMENT",)


def role_step(no: int, name: str, roles: tuple[str, ...], scope: str = "COMPANY") -> StepSpec:
    management = roles == MGMT
    return StepSpec(
        step_no=no,
        name=name,
        approver_type="ROLE",
        approver_roles=roles,
        approver_scope=scope,
        due_business_days=0,
        escalate_to_roles=() if management else MGMT,
        escalate_scope="COMPANY",
        escalate_after_business_days=1,
    )


# code, name, doc type, steps, life-cycle reference
POLICIES = [
    (
        "SALE_ORDER",
        "Sale Order",
        "SALE_ORDER",
        [role_step(1, "BH / MM approval", BH_MM, "BUSINESS_TEAM")],
        "MER-03, R01",
    ),
    (
        "ORDER_COSTING",
        "Order costing",
        "ORDER_COSTING",
        [role_step(1, "BH / MM approval", BH_MM, "BUSINESS_TEAM"), role_step(2, "Management approval", MGMT)],
        "MER-05, MGT-02, R02",
    ),
    (
        "BOM",
        "BOM (CMPT orders)",
        "BOM",
        [
            role_step(1, "Audit approval", ("INTERNAL_AUDIT",)),
            role_step(2, "BH / MM approval", BH_MM, "BUSINESS_TEAM"),
        ],
        "AUD-01, R03",
    ),
    (
        "RMPO",
        "Supplier PO / RMPO (CMPT orders)",
        "RMPO",
        [role_step(1, "BH / MM approval", BH_MM, "BUSINESS_TEAM")],
        "MER-08, R04",
    ),
    (
        "FACTORY_ALLOCATION",
        "Factory allocation",
        "FACTORY_ALLOCATION",
        [role_step(1, "Management approval", MGMT)],
        "PRM-02",
    ),
    (
        "SALES_CONTRACT",
        "Sales contract / GMPO",
        "SALES_CONTRACT",
        [role_step(1, "Management approval", MGMT)],
        "MGT-03, R05",
    ),
    (
        "SALE_ORDER_REVISION",
        "Buyer PO / Sale Order revision",
        "SALE_ORDER_REVISION",
        [role_step(1, "Management approval", MGMT)],
        "MER-11",
    ),
    (
        "SALES_CONTRACT_REVISION",
        "Sales contract / GMPO revision",
        "SALES_CONTRACT_REVISION",
        [role_step(1, "Management approval", MGMT)],
        "X1, PRM-06",
    ),
    (
        "CONTAINER_COSTING",
        "Container costing above the CBD reserve",
        "CONTAINER_COSTING",
        [role_step(1, "HOD approval", ("COMMERCIAL_HEAD",)), role_step(2, "Management approval", MGMT)],
        "COM-04, MGT-04, R20",
    ),
    (
        "PARTY",
        "New party (buyer, factory, supplier …)",
        "PARTY",
        [role_step(1, "Commercial Head approval", ("COMMERCIAL_HEAD",), "GROUP")],
        "Masters",
    ),
    (
        "PAYMENT",
        "Factory / supplier payment",
        "PAYMENT",
        [
            role_step(1, "Accounts Manager check", ("ACCOUNTS_HEAD",)),
            role_step(2, "Management approval", MGMT),
        ],
        "ACC-04",
    ),
    (
        "USER_ROLE",
        "Role that approves or gives access",
        "USER_ROLE",
        [role_step(1, "Management approval", MGMT, "GROUP")],
        "",
    ),
]
OWN_RULE = "Fortunex ERP — Management approves a powerful role before it counts."


class Command(BaseCommand):
    help = "Create the SOP approval policies for a tenant group."

    def add_arguments(self, parser):
        parser.add_argument("--group", default="FORTUNEX", help="Tenant group code.")
        parser.add_argument(
            "--reset", action="store_true", help="Overwrite existing policies with the SOP values."
        )

    @transaction.atomic
    def handle(self, *args, group: str, reset: bool, **options):
        tenant = TenantGroup.objects.filter(code=group).first()
        if tenant is None:
            raise CommandError(f"Tenant group {group} does not exist. Run bootstrap_group first.")
        dhaka = (
            Location.objects.filter(company__group=tenant, code="DHK", is_active=True)
            .values_list("pk", flat=True)
            .first()
        )
        created = updated = kept = 0
        for code, name, doc_type, steps, reference in POLICIES:
            spec = PolicySpec(
                code=code,
                name=name,
                doc_type=doc_type,
                steps=steps,
                calendar_location_id=dhaka,
                description=f"ERP Entry SOP — Order Life Cycle {reference}." if reference else OWN_RULE,
            )
            existing = ApprovalPolicy.objects.filter(group=tenant, code=code).first()
            if existing is None:
                create_policy(tenant.pk, spec)
                created += 1
            elif reset:
                update_policy(existing, spec, expected_version=existing.row_version)
                updated += 1
            else:
                kept += 1
        self.stdout.write(f"created={created} updated={updated} kept={kept}")

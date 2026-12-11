"""Standard document types (guide §1.2). Created for every tenant group; existing rows are kept,
so names an administrator changed stay changed (``reset`` restores the standard values)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fortunex.platform.documents.domain.classification import DocType
from fortunex.platform.documents.models import DocumentType


@dataclass(frozen=True, slots=True)
class TypeSpec:
    code: str
    name: str
    description: str
    auto_detect: bool
    sort_order: int


STANDARD_TYPES = (
    TypeSpec(DocType.BUYER_PO, "Buyer PO", "Purchase order or proforma invoice from a buyer", True, 10),
    TypeSpec(
        DocType.SALES_ORDER_EXCEL,
        "Sales order Excel",
        "Order sheet: styles, colours, sizes, quantities",
        True,
        20,
    ),
    TypeSpec(DocType.COST_SHEET, "Cost sheet", "Cost breakdown (CBD), LDP or costing print", True, 30),
    TypeSpec(DocType.TECH_PACK, "Tech pack", "Style spec: fabric, colourways, BOM, measurements", True, 40),
    TypeSpec(
        DocType.PACKING_INSTRUCTION, "Packing instruction", "Buyer packing details and ratios", True, 50
    ),
    TypeSpec(DocType.FACTORY_INVOICE, "Factory invoice", "Commercial invoice from a factory", True, 60),
    TypeSpec(DocType.SHIPMENT_ADVICE, "Shipment advice", "Containers, seals, B/L and invoices", True, 70),
    TypeSpec(
        DocType.COMMERCIAL_DOCUMENT,
        "Commercial document",
        "B/L, L/C, origin, packing list, own invoice",
        True,
        80,
    ),
    TypeSpec("QA_REPORT", "Quality report", "Inspection or lab test report", False, 90),
    TypeSpec("SIGNED_CONTRACT", "Signed contract", "Signed sales contract or agreement", False, 95),
    TypeSpec(DocType.OTHER, "Other", "Any other document", False, 999),
)


def seed_document_types(group_id: UUID, reset: bool = False) -> int:
    """Create missing standard types for ``group_id``. Returns how many were created."""
    created = 0
    for spec in STANDARD_TYPES:
        values = {
            "name": spec.name,
            "description": spec.description,
            "auto_detect": spec.auto_detect,
            "sort_order": spec.sort_order,
            "is_active": True,
        }
        row, was_created = DocumentType.objects.get_or_create(
            group_id=group_id, code=str(spec.code), defaults=values
        )
        created += int(was_created)
        if reset and not was_created:
            for field, value in values.items():
                setattr(row, field, value)
            row.save()
    return created

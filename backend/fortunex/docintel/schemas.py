"""JSON Schemas (2020-12) of every payload the engine produces, and which fields are required.

The schema is the contract between the readers, the AI extractor (the model must answer in it
exactly), the validation engine and the draft targets of the business modules. Field paths use
dots, with line keys for list items: ``lines.L002.sizes.M``. ``*`` in a required-field pattern
matches one path segment.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

_DATE = {"type": ["string", "null"], "format": "date"}
_TEXT = {"type": "string", "maxLength": 300}
_NUMBER = {"type": ["number", "null"], "minimum": 0}

BUYER_ORDER: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://schemas.fortunex.local/docintel/buyer-order.v1.json",
    "title": "Buyer order",
    "type": "object",
    "additionalProperties": False,
    "required": ["po_number", "buyer_name", "lines"],
    "properties": {
        "po_number": {"type": "string", "minLength": 1, "maxLength": 60},
        "buyer_name": {"type": "string", "maxLength": 200},
        "bill_to": _TEXT,
        "po_date": _DATE,
        "ship_date": _DATE,
        "delivery_date": _DATE,
        "eta": _DATE,
        "currency": {"type": ["string", "null"], "pattern": "^[A-Z]{3}$"},
        "delivery_term": {"type": ["string", "null"], "pattern": "^[A-Z]{3}$"},
        "payment_terms": _TEXT,
        "ship_mode": {"type": "string", "maxLength": 40},
        "season": {"type": "string", "maxLength": 40},
        "brand": {"type": "string", "maxLength": 100},
        "destination": {"type": "string", "maxLength": 200},
        "country": {"type": ["string", "null"], "pattern": "^[A-Z]{2}$"},
        "lines": {
            "type": "array",
            "minItems": 1,
            "maxItems": 2000,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["key", "style", "sizes"],
                "properties": {
                    "key": {"type": "string", "pattern": "^L[0-9]{3,4}$"},
                    "style": {"type": "string", "minLength": 1, "maxLength": 60},
                    "color_name": {"type": "string", "maxLength": 100},
                    "color_code": {"type": "string", "maxLength": 60},
                    "description": {"type": "string", "maxLength": 300},
                    "sizes": {
                        "type": "object",
                        "minProperties": 1,
                        "maxProperties": 60,
                        "propertyNames": {"minLength": 1, "maxLength": 20},
                        "additionalProperties": {"type": "number", "minimum": 0},
                    },
                    "quantity": _NUMBER,
                    "unit_price": _NUMBER,
                    "pack_size": {"type": ["integer", "null"], "minimum": 1},
                    "cartons": _NUMBER,
                    "carton_price": _NUMBER,
                    "amount": _NUMBER,
                },
            },
        },
        "total_quantity": _NUMBER,
        "total_amount": _NUMBER,
        "printed_total_quantity": _NUMBER,
        "printed_total_amount": _NUMBER,
    },
}

#: Payload schema of each document type that has an extractor.
SCHEMA_FOR_TYPE: dict[str, str] = {"BUYER_PO": "BUYER_ORDER", "SALES_ORDER_EXCEL": "BUYER_ORDER"}
SCHEMAS: dict[str, dict[str, Any]] = {"BUYER_ORDER": BUYER_ORDER}

#: Fields a usable draft must have (they decide the draft's confidence, AI-native §6).
REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "BUYER_ORDER": (
        "po_number",
        "buyer_name",
        "ship_date",
        "currency",
        "lines.*.style",
        "lines.*.color_name",
        "lines.*.sizes.*",
        "lines.*.unit_price",
    ),
}

#: Human labels of the fields, for the review screen and messages.
LABELS: dict[str, str] = {
    "po_number": "PO number",
    "buyer_name": "Buyer",
    "bill_to": "Bill to",
    "po_date": "PO date",
    "ship_date": "Ship date",
    "delivery_date": "Delivery date",
    "eta": "ETA",
    "currency": "Currency",
    "delivery_term": "Delivery term",
    "payment_terms": "Payment terms",
    "ship_mode": "Ship mode",
    "season": "Season",
    "brand": "Brand",
    "destination": "Destination",
    "country": "Country",
    "total_quantity": "Total quantity",
    "total_amount": "Total amount",
    "printed_total_quantity": "Printed total quantity",
    "printed_total_amount": "Printed total amount",
    "style": "Style",
    "color_name": "Colour",
    "color_code": "Colour code",
    "description": "Description",
    "quantity": "Quantity",
    "unit_price": "Unit price",
    "pack_size": "Pack size",
    "cartons": "Cartons",
    "carton_price": "Carton price",
    "amount": "Amount",
}

#: Fields computed from others; they are shown but not edited (the engine recomputes them).
DERIVED_FIELDS: dict[str, frozenset[str]] = {
    "BUYER_ORDER": frozenset({"total_quantity", "total_amount", "lines.*.quantity"}),
}


def schema_for(doc_type: str) -> tuple[str, dict[str, Any]] | None:
    name = SCHEMA_FOR_TYPE.get(doc_type)
    return (name, SCHEMAS[name]) if name else None


def in_schema_order(schema: dict[str, Any], value: Any) -> Any:
    """The same value with its keys in the schema's order; keys the schema does not name stay last.

    Records are stored as PostgreSQL ``jsonb``, which does not keep the order of keys."""
    if isinstance(value, list):
        items = schema.get("items")
        return [in_schema_order(items, v) for v in value] if isinstance(items, dict) else value
    properties = schema.get("properties")
    if not isinstance(value, dict) or not isinstance(properties, dict):
        return value
    keys = [k for k in properties if k in value] + [k for k in value if k not in properties]
    return {k: in_schema_order(properties.get(k, {}), value[k]) for k in keys}


def schema_hash(schema: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest()


def matches(pattern: str, path: str) -> bool:
    """``lines.*.sizes.*`` matches ``lines.L001.sizes.M``."""
    want, have = pattern.split("."), path.split(".")
    return len(want) == len(have) and all(w in ("*", h) for w, h in zip(want, have, strict=True))


def label(path: str) -> str:
    """``lines.L002.sizes.M`` → ``Line L002 · Size M``; ``po_number`` → ``PO number``."""
    parts = path.split(".")
    if parts[0] == "lines" and len(parts) >= 3:
        rest = parts[2:]
        if rest[0] == "sizes" and len(rest) == 2:
            return f"Line {parts[1]} · Size {rest[1]}"
        return f"Line {parts[1]} · {LABELS.get(rest[0], rest[0])}"
    return LABELS.get(path, path.replace("_", " ").capitalize())

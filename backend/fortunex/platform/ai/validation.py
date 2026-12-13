"""Validation Engine (AI-native §4.2, ⑤): the payload against its JSON Schema, after normalising.

Normalising makes values comparable, never invents them: text is trimmed, codes are upper-cased,
empty codes become null, and derived fields (line quantity, totals) are recomputed from the parts.
Every schema violation becomes an error issue on the field's path; an error caps that field's
confidence at 0 and blocks submission until a reviewer corrects it.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from fortunex.docintel.schemas import SCHEMAS, label


@dataclass(frozen=True, slots=True)
class Issue:
    path: str
    code: str
    message: str

    def as_json(self) -> dict[str, str]:
        return {"path": self.path, "code": self.code, "message": self.message}


_CODES = ("currency", "delivery_term", "country")


def _text(value: Any) -> Any:
    return " ".join(value.split()) if isinstance(value, str) else value


def _number(value: Any) -> Any:
    return round(value, 4) if isinstance(value, float) else value


def _empty(prop: dict[str, Any]) -> Any:
    kinds = prop.get("type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    return None if "null" in kinds or "string" not in kinds else ""


def _complete(record: dict[str, Any], schema: dict[str, Any], *, skip: tuple[str, ...]) -> None:
    """Every field the schema defines is present, so a reviewer can fill in what a reader missed."""
    for name, prop in schema.get("properties", {}).items():
        if name not in skip and name not in record and isinstance(prop, dict):
            record[name] = _empty(prop)


def normalise(schema_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(payload)
    if schema_name != "BUYER_ORDER":
        return out
    schema = SCHEMAS[schema_name]
    _complete(out, schema, skip=("lines",))
    line_schema = schema["properties"]["lines"]["items"]
    for line in out.get("lines") or []:
        if isinstance(line, dict):
            _complete(line, line_schema, skip=("key", "sizes"))
            line.setdefault("sizes", {})
    for name, value in list(out.items()):
        if name != "lines":
            out[name] = _text(value)
    for name in _CODES:
        value = out.get(name)
        out[name] = value.upper() if isinstance(value, str) and value else None
    lines = out.get("lines")
    if isinstance(lines, list):
        total_qty, total_amount = 0.0, 0.0
        for line in lines:
            if not isinstance(line, dict):
                continue
            for name, value in list(line.items()):
                if name not in ("sizes",):
                    line[name] = _number(_text(value))
            sizes = line.get("sizes")
            if isinstance(sizes, dict):
                line["sizes"] = {_text(str(k)): _number(v) for k, v in sizes.items() if str(k).strip()}
                numbers = [
                    v
                    for v in line["sizes"].values()
                    if isinstance(v, int | float) and not isinstance(v, bool)
                ]
                quantity = round(sum(numbers), 3)
                line["quantity"] = int(quantity) if float(quantity).is_integer() else quantity
                total_qty += quantity
            amount = line.get("amount")
            if isinstance(amount, int | float) and not isinstance(amount, bool):
                total_amount += amount
        out["total_quantity"] = int(total_qty) if total_qty.is_integer() else round(total_qty, 3)
        out["total_amount"] = round(total_amount, 2)
    return out


def _dotted(error: ValidationError, payload: dict[str, Any]) -> str:
    parts: list[str] = []
    node: Any = payload
    for step in error.absolute_path:
        if isinstance(step, int) and isinstance(node, list):
            item = node[step] if step < len(node) else {}
            parts.append(str(item.get("key", step)) if isinstance(item, dict) else str(step))
            node = item
        else:
            parts.append(str(step))
            node = node.get(step) if isinstance(node, dict) else None
    if error.validator == "required" and isinstance(error.instance, dict):
        missing = [p for p in error.validator_value if p not in error.instance]
        if missing:
            parts.append(str(missing[0]))
    return ".".join(parts)


def _message(error: ValidationError, path: str) -> str:
    name = label(path) if path else "The record"
    kind = error.validator
    if kind == "required":
        return f"{name} is required."
    if kind == "minItems" and path == "lines":
        return "The order has no lines."
    if kind in ("minItems", "minProperties"):
        return f"{name} is empty."
    if kind == "format":
        return f"{name} must be a date (YYYY-MM-DD)."
    if kind == "pattern":
        return f"{name} has the wrong format."
    if kind == "type":
        wanted = error.validator_value if isinstance(error.validator_value, str) else error.validator_value[0]
        kind_text = (
            "a number" if wanted in ("number", "integer") else "text" if wanted == "string" else wanted
        )
        return f"{name} must be {kind_text}."
    if kind == "minimum":
        return f"{name} cannot be negative."
    if kind in ("maxLength", "maxItems", "maxProperties"):
        return f"{name} is too long."
    if kind in ("minLength",):
        return f"{name} is empty."
    if kind == "additionalProperties":
        return f"{name} has a field that does not belong to it."
    return f"{name}: {error.message}"


def validate(schema_name: str, payload: dict[str, Any]) -> list[Issue]:
    validator = Draft202012Validator(SCHEMAS[schema_name], format_checker=Draft202012Validator.FORMAT_CHECKER)
    issues: dict[str, Issue] = {}
    for error in sorted(validator.iter_errors(payload), key=lambda e: list(map(str, e.absolute_path))):
        path = _dotted(error, payload)
        issues.setdefault(path, Issue(path, f"schema.{error.validator}", _message(error, path)))
    keys = [line.get("key") for line in payload.get("lines", []) if isinstance(line, dict)]
    if len(keys) != len(set(keys)):
        issues.setdefault("lines", Issue("lines", "schema.unique_keys", "Two lines have the same key."))
    return list(issues.values())


def error_paths(issues: Sequence[Issue]) -> list[str]:
    return [i.path or "" for i in issues]

"""Extraction Engine (AI-native §4.2, ③–④).

Fixed-layout readers first: their values are read by rule (support 100) and they report their own
arithmetic checks. Only a document no reader recognises goes to the AI extractor, through the
model gateway, with the type's JSON Schema. Without a reader and without AI the document waits for
manual entry (``NoReader``): nobody is blocked and nothing is guessed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from fortunex.docintel import SourceDocument
from fortunex.docintel import read as read_fixed
from fortunex.docintel.model import Check, Severity, line_key
from fortunex.docintel.prompts import EXTRACT_KEY_PREFIX
from fortunex.docintel.schemas import schema_for
from fortunex.platform.ai import gateway
from fortunex.platform.ai.domain.rules import Engine


class NoReader(Exception):
    """Nothing can read this document automatically now (code: ``no_reader``, ``ai_unavailable``,
    ``ai_budget_exhausted``, ``invalid_output``)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(slots=True)
class ExtractedRecord:
    payload: dict[str, Any]
    checks: list[Check] = field(default_factory=list)


@dataclass(slots=True)
class ExtractionResult:
    engine: Engine
    schema_name: str
    reader: str = ""
    buyer_format: str = ""
    records: list[ExtractedRecord] = field(default_factory=list)
    file_checks: list[Check] = field(default_factory=list)
    prompt_version_id: UUID | None = None
    model: str = ""


def extract(
    source: SourceDocument,
    *,
    doc_type: str,
    reader: str,
    buyer_format: str,
    company_id: UUID,
    group_id: UUID,
    run_id: UUID | None,
) -> ExtractionResult:
    found = schema_for(doc_type)
    if found is None:
        raise NoReader(
            "no_reader", f"There is no extractor for {doc_type or 'documents without a type'} yet."
        )
    schema_name, _ = found
    if reader:
        output = read_fixed(source, reader)
        return ExtractionResult(
            engine=Engine.FIXED_READER,
            schema_name=schema_name,
            reader=output.reader,
            buyer_format=buyer_format or output.buyer_format,
            records=[ExtractedRecord(r.to_payload(), list(r.checks)) for r in output.records],
            file_checks=list(output.checks),
        )
    try:
        answer = gateway.generate(
            task=f"extract.{schema_name}",
            prompt_key=f"{EXTRACT_KEY_PREFIX}{schema_name}",
            values={"file_name": source.name, "document": source.text()},
            company_id=company_id,
            group_id=group_id,
            run_id=run_id,
        )
    except gateway.AiUnavailable as exc:
        raise NoReader(
            "ai_unavailable",
            f"No fixed reader knows this layout, and {exc.message[0].lower()}{exc.message[1:]}",
        ) from exc
    except gateway.AiBudgetExhausted as exc:
        raise NoReader("ai_budget_exhausted", exc.message) from exc
    except gateway.InvalidModelOutput as exc:
        raise NoReader(
            "invalid_output", f"The AI answer did not match the {schema_name} schema: {exc}"
        ) from exc
    records = [
        ExtractedRecord(_with_line_keys(r)) for r in answer.data.get("records", []) if isinstance(r, dict)
    ]
    for record in records:
        record.checks.append(
            Check(
                Severity.WARNING, "AI_READ", "Read by AI: every value must be checked against the document."
            )
        )
    return ExtractionResult(
        engine=Engine.AI_MODEL,
        schema_name=schema_name,
        records=records,
        prompt_version_id=answer.prompt_version.pk,
        model=answer.model,
    )


def _with_line_keys(payload: dict[str, Any]) -> dict[str, Any]:
    """Line keys are the engine's, not the model's: renumber them in document order."""
    lines = payload.get("lines")
    if isinstance(lines, list):
        for n, line in enumerate(lines, start=1):
            if isinstance(line, dict):
                line["key"] = line_key(n)
    return payload

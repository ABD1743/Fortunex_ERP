"""Classification Engine: which document is this, which layout, how sure (AI-native §4.2, ②).

Order of authority:

1. A type a **person** chose or confirmed (``type_source`` USER) is final.
2. A **specific buyer layout** recognised by the Hub's rules (Wal-Mart, Catalyst …) names the
   reader and buyer format; it is certain (100) and wins over a scored rules type.
3. The **intake rules** type (``type_source`` RULES) with its score.
4. The **AI classifier**, only for a document with no type, through the model gateway. Its type is
   recorded on the document with the ``[AI]`` columns when it reaches the green threshold;
   otherwise it is only a suggestion on the run and a person decides.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from fortunex.docintel import SourceDocument, recognise
from fortunex.docintel.prompts import CLASSIFY_KEY
from fortunex.platform.ai import gateway
from fortunex.platform.ai.domain.rules import TypeSource
from fortunex.platform.documents import services as documents
from fortunex.platform.documents.models import Document, DocumentType

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ClassificationOutcome:
    doc_type: str  # "" when nobody knows yet
    source: TypeSource | None
    confidence: float  # 0–100
    reader: str = ""
    buyer_format: str = ""
    reader_needs_file: bool = False
    reasons: list[str] = field(default_factory=list)
    ai_suggestion: dict[str, Any] | None = None

    def as_json(self) -> dict[str, Any]:
        return {
            "doc_type": self.doc_type,
            "source": self.source.value if self.source else None,
            "confidence": round(self.confidence, 2),
            "reader": self.reader,
            "buyer_format": self.buyer_format,
            "reasons": self.reasons,
            "ai_suggestion": self.ai_suggestion,
        }


def classify(
    document: Document, source: SourceDocument, *, green: int, run_id: Any = None
) -> ClassificationOutcome:
    in_force = document.doc_type.code if document.doc_type else ""
    by_person = document.type_source == TypeSource.USER.value
    out = ClassificationOutcome(in_force, None, 0.0)
    if in_force:
        out.source = TypeSource.USER if by_person else TypeSource(document.type_source)
        out.confidence = 100.0 if by_person else float(document.type_confidence or 0)
        out.reasons.append(
            f"Type {in_force} set by {'a person' if by_person else document.type_source.lower()}."
        )

    found = recognise(source, doc_type=in_force or None)
    if found is not None:
        out.reader, out.buyer_format, out.reader_needs_file = (
            found.reader,
            found.buyer_format,
            found.needs_file,
        )
        out.reasons.append(f"Layout recognised: {found.label}.")
        if not in_force:
            out.doc_type, out.source, out.confidence = found.doc_type, TypeSource.LAYOUT, 100.0
        elif found.doc_type == in_force or _same_schema(found.doc_type, in_force):
            out.confidence = 100.0
        elif by_person:
            out.reader = out.buyer_format = ""
            out.reader_needs_file = False
            out.reasons.append(f"The layout looks like {found.doc_type}, but a person chose {in_force}.")
        else:
            out.reasons.append(f"The layout is {found.doc_type}; the scored type {in_force} is replaced.")
            out.doc_type, out.source, out.confidence = found.doc_type, TypeSource.LAYOUT, 100.0

    if not out.doc_type:
        _ask_model(document, source, out, green=green, run_id=run_id)
    return out


def _same_schema(a: str, b: str) -> bool:
    from fortunex.docintel.schemas import SCHEMA_FOR_TYPE

    return bool(SCHEMA_FOR_TYPE.get(a)) and SCHEMA_FOR_TYPE.get(a) == SCHEMA_FOR_TYPE.get(b)


def _ask_model(
    document: Document, source: SourceDocument, out: ClassificationOutcome, *, green: int, run_id: Any
) -> None:
    company = document.company
    types = list(
        DocumentType.objects.filter(group_id=company.group_id, is_active=True).values_list(
            "code", "name", "description"
        )
    )
    listing = "\n".join(f"- {code}: {name}" + (f" ({desc})" if desc else "") for code, name, desc in types)
    try:
        answer = gateway.generate(
            task="classify",
            prompt_key=CLASSIFY_KEY,
            values={"doc_types": listing, "file_name": source.name, "document": source.text()},
            company_id=document.company_id,
            group_id=company.group_id,
            run_id=run_id,
        )
    except (gateway.AiUnavailable, gateway.AiBudgetExhausted, gateway.InvalidModelOutput) as exc:
        out.reasons.append(f"AI classifier not used: {exc}")
        return
    data = answer.data
    code = str(data.get("doc_type", "")).upper()
    confidence = round(float(data.get("confidence", 0)) * 100, 2)
    out.ai_suggestion = {
        "doc_type": code,
        "confidence": confidence,
        "buyer_name": data.get("buyer_name", ""),
        "reasons": data.get("reasons", []),
        "prompt_version_id": str(answer.prompt_version.pk),
        "model": answer.model,
    }
    if code not in {c for c, _, _ in types} or code == "OTHER":
        out.reasons.append(f"AI classifier: {code or 'nothing'} is not a type that can be read.")
        return
    if confidence < green:
        out.reasons.append(
            f"AI classifier suggests {code} at {confidence:g}; a person must confirm the type."
        )
        return
    if documents.apply_ai_type(document.pk, code, Decimal(str(confidence))):
        out.reasons.append(f"AI classifier set the type {code} at {confidence:g}.")
    out.doc_type, out.source, out.confidence = code, TypeSource.AI, confidence

"""Which fixed reader reads this file (the Hub's ``workflows.detect`` / ``fixed_reader``).

Recognition only looks at the stored text. A recognised file is read by rules, never sent to a
model: its values are deterministic and its arithmetic is checked against the document's own totals.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from fortunex.docintel.model import ReaderOutput, error
from fortunex.docintel.readers import BY_KEY, READERS, ReaderSpec
from fortunex.docintel.source import SourceDocument

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Recognition:
    reader: str
    doc_type: str
    buyer_format: str
    label: str
    needs_file: bool


def recognise(source: SourceDocument, doc_type: str | None = None) -> Recognition | None:
    """The first reader whose layout rules match.

    A specific buyer layout is returned whatever ``doc_type`` says: the layout is stronger evidence
    than a scored classification (the Classification Engine records the disagreement). A generic
    reader is returned only when ``doc_type`` is one it accepts."""
    for spec in READERS:
        if not spec.specific and doc_type not in spec.accepts:
            continue
        try:
            if spec.recognises(source):
                return Recognition(spec.key, spec.doc_type, spec.buyer_format, spec.label, spec.needs_file)
        except Exception:  # a recogniser must never stop the others (damaged text, odd grids)
            logger.warning("docintel recogniser %s failed on %s", spec.key, source.name, exc_info=True)
    return None


def reader_spec(key: str) -> ReaderSpec:
    try:
        return BY_KEY[key]
    except KeyError:
        raise LookupError(f"Unknown docintel reader {key!r}") from None


def read(source: SourceDocument, reader: str) -> ReaderOutput:
    """Read ``source`` with the named reader. A reader that crashes on a file reports it as an
    error on the output (the document goes to a person) instead of raising."""
    spec = reader_spec(reader)
    output = ReaderOutput(reader=spec.key, doc_type=spec.doc_type, buyer_format=spec.buyer_format)
    try:
        output.records = spec.read(source)
    except Exception as exc:
        logger.warning("docintel reader %s failed on %s", spec.key, source.name, exc_info=True)
        output.checks.append(
            error(
                "READER_FAILED", f"The {spec.label} reader could not read this file ({type(exc).__name__})."
            )
        )
    if not output.records and not output.checks:
        output.checks.append(error("NOTHING_READ", f"The {spec.label} reader found no order in this file."))
    return output

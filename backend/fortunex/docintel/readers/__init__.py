"""Fixed-layout readers, in the order they are tried (Hub ``workflows.FIXED`` order: the most
specific layouts first, the generic order sheet last).

Every reader module defines ``KEY``, ``DOC_TYPE``, ``BUYER_FORMAT``, ``LABEL``,
``recognises(source) -> bool`` and ``read(source) -> list[BuyerOrder]``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType

from fortunex.docintel.model import BuyerOrder
from fortunex.docintel.readers import (
    catalyst_po,
    cencosud_pi,
    falabella_pi,
    falabella_po,
    order_sheet,
    walmart_po,
)
from fortunex.docintel.source import SourceDocument


@dataclass(frozen=True, slots=True)
class ReaderSpec:
    key: str
    doc_type: str
    buyer_format: str
    label: str
    recognises: Callable[[SourceDocument], bool]
    read: Callable[[SourceDocument], list[BuyerOrder]]
    needs_file: bool = False
    #: A specific buyer layout is evidence of its own and is used whatever the scored type says. A
    #: generic reader (any order sheet) is used only for files already typed as one of ``accepts``:
    #: packing lists and shipment advices have style, size and quantity columns too.
    specific: bool = True
    accepts: frozenset[str] = frozenset()


def _spec(module: ModuleType, needs_file: bool = False, specific: bool = True) -> ReaderSpec:
    return ReaderSpec(
        module.KEY,
        module.DOC_TYPE,
        module.BUYER_FORMAT,
        module.LABEL,
        module.recognises,
        module.read,
        needs_file,
        specific,
        frozenset(module.ACCEPTS),
    )


READERS: tuple[ReaderSpec, ...] = (
    _spec(walmart_po),
    _spec(catalyst_po, needs_file=True),
    _spec(falabella_pi),
    _spec(falabella_po),
    _spec(cencosud_pi, needs_file=True),
    _spec(order_sheet, specific=False),
)
BY_KEY: dict[str, ReaderSpec] = {r.key: r for r in READERS}

"""One business order, one ERP record: the identity of a buyer order (framework-free).

The same PO reaches Fortunex more than once: e-mailed again, uploaded by two people, read again
after it was saved, or written with other spaces and dashes. ``order_key`` gives all of them the
same key: the buyer (the matched master-data party, else its printed name) and the PO number without
its punctuation. The slash is kept: ``4501/1`` and ``4501/2`` are two deliveries, two orders.

The database holds one draft per company and key that is sent for approval or saved
(``ai_draft_order_uq``), so two people cannot approve the same PO at the same moment either.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Any

MAX_KEY = 200
BUYER_MATCHED = 90  # the score from which master data is taken as the buyer (ORD-BUYER-MATCH)

_PUNCTUATION = re.compile(r"[\s\-‐-―._#:]+")
#: "PI-4" or "PO/1" after the number both documents share.
_SUFFIX = re.compile(r"[\-/]\d{1,2}$")


def po_key(po_number: object) -> str:
    """``"PO-77 "``, ``"po 77"`` → ``PO77``; ``"4501/1"`` stays apart from ``"4501/2"``."""
    text = unicodedata.normalize("NFKC", str(po_number or "")).upper()
    return _PUNCTUATION.sub("", text)


def base_number(po_number: object) -> str:
    """The number a proforma and its PO share: ``MV27CL1FOT-4`` and ``MV27CL1FOT/1`` → ``MV27CL1FOT``."""
    return _SUFFIX.sub("", str(po_number or "").strip())


def buyer_key(payload: Mapping[str, Any], matches: Mapping[str, Any]) -> str:
    match = matches.get("buyer_name") or {}
    if match.get("id") and int(match.get("score") or 0) >= BUYER_MATCHED:
        return f"party:{match['id']}"
    name = unicodedata.normalize("NFKC", str(payload.get("buyer_name") or "")).upper()
    return "name:" + re.sub(r"[^\w]+", "", name)[:80]


def order_key(schema_name: str, payload: Mapping[str, Any], matches: Mapping[str, Any]) -> str:
    """Empty when the payload is not an order or has no PO number (it cannot be submitted then)."""
    number = po_key(payload.get("po_number"))
    if schema_name != "BUYER_ORDER" or not number:
        return ""
    return f"{buyer_key(payload, matches)}|{number}"[:MAX_KEY]

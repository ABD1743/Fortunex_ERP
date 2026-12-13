"""Master-data matchers for AI Platform Core: buyer names and currency codes in documents.

Matching never creates master data. A buyer is matched to a live party with the CUSTOMER role: an
equal name key is exact (100); otherwise the best trigram similarity × 100, with the closest
candidates offered to the reviewer.
"""

from __future__ import annotations

from django.contrib.postgres.search import TrigramSimilarity

from fortunex.modules.masters.domain import rules
from fortunex.modules.masters.domain.rules import PartyRole, PartyStatus
from fortunex.modules.masters.models import Currency, Party
from fortunex.platform.ai.matching import MatchQuery, MatchResult, register_matcher

MAX_CANDIDATES = 3
MIN_SIMILARITY = 0.3


def _candidate(party: Party, score: float) -> dict[str, object]:
    return {"id": str(party.pk), "code": party.code, "label": party.name, "score": round(score * 100)}


def match_buyer(query: MatchQuery) -> MatchResult:
    buyers = Party.objects.filter(
        group_id=query.group_id, status=PartyStatus.ACTIVE, roles__role=PartyRole.CUSTOMER
    ).distinct()
    key = rules.name_key(query.value)
    exact = buyers.filter(name_key=key).first() if key else None
    if exact is not None:
        return MatchResult(100, str(exact.pk), exact.code, exact.name, [_candidate(exact, 1.0)])
    scored = list(
        buyers.annotate(score=TrigramSimilarity("name", query.value))
        .filter(score__gte=MIN_SIMILARITY)
        .order_by("-score")[:MAX_CANDIDATES]
    )
    if not scored:
        return MatchResult(0)
    best = scored[0]
    return MatchResult(
        round(float(best.score) * 100),
        str(best.pk),
        best.code,
        best.name,
        [_candidate(p, float(p.score)) for p in scored],
    )


def match_currency(query: MatchQuery) -> MatchResult:
    code = query.value.strip().upper()
    currency = Currency.objects.filter(code=code).first()
    if currency is None:
        return MatchResult(0)
    if not currency.is_active:
        return MatchResult(0, currency.code, currency.code, f"{currency.code} (not active)")
    return MatchResult(100, currency.code, currency.code, currency.name)


def install() -> None:
    register_matcher("party.buyer", match_buyer)
    register_matcher("currency", match_currency)

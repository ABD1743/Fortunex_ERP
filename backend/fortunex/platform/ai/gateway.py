"""Model gateway (AI-native architecture §4.8): the only way from the ERP to a language model.

``generate`` resolves the approved prompt version, applies the guardrails and the company's kill
switch and monthly budget, calls the provider, validates the answer against the output schema, and
writes ``ai.invocation`` (numbers and hashes, never the document text).

Providers:

* ``none`` (default): every AI step reports ``ai_unavailable``. Fixed readers and people carry on.
* ``gemini``: Generative Language REST API with JSON-schema constrained output. The key comes from
  Key Vault (``AI_GEMINI_API_KEY``). Decision A2 (paid tier, no-training terms) must be settled
  before production sets it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from typing import Any, Protocol
from uuid import UUID

import requests
from django.conf import settings
from django.db.models import Sum
from django.utils import timezone
from jsonschema import Draft202012Validator

from fortunex.platform.ai.domain.rules import InvocationOutcome
from fortunex.platform.ai.models import CompanySetting, Invocation, PromptVersion
from fortunex.platform.ai.prompts import resolve
from fortunex.shared_kernel.application.context import current_context
from fortunex.shared_kernel.domain.errors import BusinessRuleViolation

logger = logging.getLogger(__name__)


class AiUnavailable(BusinessRuleViolation):
    code = "ai_unavailable"
    default_message = "AI is not available for this company now. The document waits for manual entry."


class AiBudgetExhausted(BusinessRuleViolation):
    code = "ai_budget_exhausted"
    default_message = "This month's AI budget is used up. The document waits for manual entry."


class AiTemporaryError(Exception):
    """The provider is down or rate-limited: the caller retries later."""


class InvalidModelOutput(Exception):
    """The answer did not match the output schema; it was discarded."""


# --- guardrails ------------------------------------------------------------------------------------
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,4})?\b")


def _luhn(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def redact(text: str) -> str:
    """Card numbers (Luhn-valid) and IBANs never leave the ERP. Bank details are never needed to
    read an order, and the model must never see them."""

    def card(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m[0])
        return "[REDACTED CARD]" if 13 <= len(digits) <= 19 and _luhn(digits) else m[0]

    return _IBAN.sub("[REDACTED IBAN]", _CARD.sub(card, text))


def _sha(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


# --- providers -------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class ProviderAnswer:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class Provider(Protocol):
    name: str
    model: str

    def generate(self, prompt: str, schema: Mapping[str, Any]) -> ProviderAnswer: ...


_UNSUPPORTED = frozenset(
    {
        "$schema",
        "$id",
        "pattern",
        "propertyNames",
        "minProperties",
        "maxProperties",
        "minLength",
        "maxLength",
        "format",
    }
)


def provider_schema(schema: Any) -> Any:
    """The subset of JSON Schema the provider enforces while generating. The full schema is
    enforced afterwards by the gateway, so dropping keywords here only loosens the first pass."""
    if isinstance(schema, list):
        return [provider_schema(s) for s in schema]
    if not isinstance(schema, Mapping):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in _UNSUPPORTED:
            continue
        if key == "type" and isinstance(value, list):
            non_null = [t for t in value if t != "null"]
            out["type"] = non_null[0] if len(non_null) == 1 else non_null
            if "null" in value:
                out["nullable"] = True
            continue
        out[key] = provider_schema(value)
    return out


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, endpoint: str, timeout: float) -> None:
        if not api_key:
            raise AiUnavailable("AI_GEMINI_API_KEY is not set.")
        self.model = model
        self._url = f"{endpoint.rstrip('/')}/v1beta/models/{model}:generateContent"
        self._key = api_key
        self._timeout = timeout
        self._session = requests.Session()

    def generate(self, prompt: str, schema: Mapping[str, Any]) -> ProviderAnswer:
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseSchema": provider_schema(schema),
            },
        }
        try:
            response = self._session.post(
                self._url, json=body, headers={"x-goog-api-key": self._key}, timeout=(5, self._timeout)
            )
        except requests.RequestException as exc:
            raise AiTemporaryError(f"Gemini not reachable: {type(exc).__name__}") from exc
        if response.status_code == 429 or response.status_code >= 500:
            raise AiTemporaryError(f"Gemini answered HTTP {response.status_code}")
        if response.status_code != 200:
            raise AiUnavailable(f"Gemini refused the request (HTTP {response.status_code}).")
        data = response.json()
        candidates = data.get("candidates") or []
        parts = (candidates[0].get("content") or {}).get("parts") if candidates else None
        if not parts:
            reason = (candidates[0].get("finishReason") if candidates else None) or "no answer"
            raise InvalidModelOutput(f"Gemini gave no content ({reason}).")
        usage = data.get("usageMetadata") or {}
        return ProviderAnswer(
            text="".join(p.get("text", "") for p in parts),
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=int(usage.get("candidatesTokenCount") or 0),
            model=str(data.get("modelVersion") or self.model),
        )


_test_provider: Provider | None = None


def use_provider(provider: Provider | None) -> None:
    """Tests (and the evaluation harness) plug in a provider; None restores the configured one."""
    global _test_provider
    _test_provider = provider


@lru_cache(maxsize=1)
def _configured() -> Provider | None:
    conf = settings.FORTUNEX
    name = conf.get("AI_PROVIDER", "none")
    if name == "gemini":
        return GeminiProvider(
            conf.get("AI_GEMINI_API_KEY", ""),
            conf.get("AI_GEMINI_MODEL", "gemini-2.5-flash"),
            conf.get("AI_GEMINI_ENDPOINT", "https://generativelanguage.googleapis.com"),
            float(conf.get("AI_TIMEOUT_SECONDS", 120)),
        )
    if name != "none":
        logger.error("Unknown AI_PROVIDER %r: AI is off", name)
    return None


def provider() -> Provider | None:
    return _test_provider if _test_provider is not None else _configured()


def reset_provider_cache() -> None:
    _configured.cache_clear()


# --- budget ----------------------------------------------------------------------------------------
def _month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def spent_this_month(company_id: UUID) -> Decimal:
    total = Invocation.objects.filter(
        company_id=company_id, created_at__gte=_month_start(timezone.now())
    ).aggregate(s=Sum("cost_usd"))["s"]
    return total or Decimal(0)


def company_setting(company_id: UUID) -> tuple[bool, Decimal]:
    row = CompanySetting.objects.filter(company_id=company_id).first()
    default = Decimal(str(settings.FORTUNEX.get("AI_MONTHLY_BUDGET_USD", 100)))
    if row is None:
        return True, default
    return row.ai_enabled, row.monthly_budget_usd if row.monthly_budget_usd is not None else default


def _cost(input_tokens: int, output_tokens: int) -> Decimal:
    conf = settings.FORTUNEX
    per_in = Decimal(str(conf.get("AI_PRICE_PER_MTOK_IN", "0.30")))
    per_out = Decimal(str(conf.get("AI_PRICE_PER_MTOK_OUT", "2.50")))
    return ((per_in * input_tokens + per_out * output_tokens) / Decimal(1_000_000)).quantize(
        Decimal("0.000001")
    )


@dataclass(frozen=True, slots=True)
class AiStatus:
    provider: str
    model: str
    enabled: bool
    budget_usd: Decimal
    spent_usd: Decimal

    @property
    def available(self) -> bool:
        return self.provider != "none" and self.enabled and self.spent_usd < self.budget_usd


def status(company_id: UUID) -> AiStatus:
    p = provider()
    enabled, budget = company_setting(company_id)
    return AiStatus(
        p.name if p else "none", p.model if p else "", enabled, budget, spent_this_month(company_id)
    )


# --- generate --------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Generation:
    data: dict[str, Any]
    prompt_version: PromptVersion
    model: str
    invocation_id: UUID


def generate(
    *,
    task: str,
    prompt_key: str,
    values: Mapping[str, str],
    company_id: UUID,
    group_id: UUID,
    run_id: UUID | None = None,
) -> Generation:
    """Call the model for ``task`` with the approved version of ``prompt_key``.

    Raises ``AiUnavailable`` (off, no provider, no approved prompt), ``AiBudgetExhausted``,
    ``AiTemporaryError`` (retry later) or ``InvalidModelOutput``.
    """
    p = provider()
    if p is None:
        raise AiUnavailable()
    enabled, budget = company_setting(company_id)
    if not enabled:
        raise AiUnavailable("AI is switched off for this company.")
    if spent_this_month(company_id) >= budget:
        raise AiBudgetExhausted()
    version = resolve(group_id, prompt_key)
    from fortunex.docintel.prompts import render

    limit = int(settings.FORTUNEX.get("AI_MAX_INPUT_CHARS", 120_000))
    safe = {k: redact(v)[:limit] if k == "document" else v for k, v in values.items()}
    prompt = render(version.template, **safe)
    ctx = current_context()
    log = {
        "company_id": company_id,
        "run_id": run_id,
        "task": task[:40],
        "prompt_version": version,
        "provider": p.name,
        "model": p.model,
        "input_sha256": _sha(prompt),
        "user_id": ctx.user_id if ctx else None,
    }
    started = time.monotonic()
    try:
        answer = p.generate(prompt, version.output_schema)
    except (AiTemporaryError, AiUnavailable, InvalidModelOutput) as exc:
        _log(**log, outcome=InvocationOutcome.ERROR, error_code=type(exc).__name__, started=started)
        raise
    except Exception as exc:  # a provider bug must not lose the call record
        _log(**log, outcome=InvocationOutcome.ERROR, error_code=type(exc).__name__, started=started)
        raise AiTemporaryError(f"{type(exc).__name__}: {exc}") from exc
    tokens = {"input_tokens": answer.input_tokens, "output_tokens": answer.output_tokens}
    log["model"] = answer.model[:80]
    try:
        data = json.loads(answer.text)
        errors = sorted(Draft202012Validator(version.output_schema).iter_errors(data), key=str)
        if errors or not isinstance(data, dict):
            raise InvalidModelOutput(errors[0].message if errors else "The answer is not an object.")
    except (ValueError, InvalidModelOutput) as exc:
        _log(
            **log,
            **tokens,
            outcome=InvocationOutcome.INVALID_OUTPUT,
            error_code="schema",
            output_sha256=_sha(answer.text),
            started=started,
        )
        raise InvalidModelOutput(str(exc)[:300]) from exc
    invocation = _log(
        **log, **tokens, outcome=InvocationOutcome.OK, output_sha256=_sha(answer.text), started=started
    )
    return Generation(data, version, answer.model, invocation.pk)


def _log(*, started: float, **fields: Any) -> Invocation:
    tokens_in, tokens_out = int(fields.get("input_tokens", 0)), int(fields.get("output_tokens", 0))
    return Invocation.objects.create(
        **fields,
        cost_usd=_cost(tokens_in, tokens_out),
        latency_ms=int((time.monotonic() - started) * 1000),
    )

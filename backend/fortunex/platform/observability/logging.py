"""Structured JSON logs (one object per line) enriched with the request context."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from fortunex.shared_kernel.application.context import current_context

_RESERVED = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        ctx = current_context()
        record.correlation_id = ctx.correlation_id if ctx else None
        record.user_id = str(ctx.user_id) if ctx and ctx.user_id else None
        record.company_id = str(ctx.active_company_id) if ctx and ctx.active_company_id else None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_") and value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)

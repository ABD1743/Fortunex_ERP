"""Typed access to environment variables.

All configuration comes from the environment (12-factor). In Azure the values are injected
from Key Vault references; locally they come from ``backend/.env`` (never committed).
A missing required variable fails fast at start-up instead of producing a half-configured process.
"""

from __future__ import annotations

import builtins
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

_MISSING = object()
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}


class Env:
    def __init__(self, environ: dict[str, str] | None = None) -> None:
        self._environ = environ if environ is not None else os.environ

    def _raw(self, name: builtins.str, default: object) -> builtins.str | object:
        value = self._environ.get(name)
        if value is None:
            if default is _MISSING:
                raise ImproperlyConfigured(f"Environment variable {name} is required but not set.")
            return default
        return value

    def str(self, name: builtins.str, default: object = _MISSING) -> builtins.str:
        value = self._raw(name, default)
        return value if isinstance(value, str) else builtins.str(value)

    def int(self, name: builtins.str, default: object = _MISSING) -> builtins.int:
        value = self._raw(name, default)
        try:
            return builtins.int(value)  # type: ignore[call-overload]
        except (TypeError, ValueError) as exc:
            raise ImproperlyConfigured(f"Environment variable {name} must be an integer.") from exc

    def bool(self, name: builtins.str, default: object = _MISSING) -> builtins.bool:
        value = self._raw(name, default)
        if isinstance(value, bool):
            return value
        text = builtins.str(value).strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise ImproperlyConfigured(f"Environment variable {name} must be a boolean (true/false).")

    def list(
        self, name: builtins.str, default: object = _MISSING, sep: builtins.str = ","
    ) -> builtins.list[builtins.str]:
        value = self._raw(name, default)
        if isinstance(value, list):
            return value
        return [item.strip() for item in builtins.str(value).split(sep) if item.strip()]


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding variables already set.

    Used only by local development settings. Production never reads a file.
    """
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)

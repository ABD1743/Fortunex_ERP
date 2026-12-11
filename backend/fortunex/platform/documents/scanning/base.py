"""Malware scanning port. A file is unreadable for everyone until a scanner says it is CLEAN."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True, slots=True)
class ScanVerdict:
    status: str  # CLEAN | INFECTED | PENDING (verdict not available yet)
    engine: str
    detail: str = ""


class ScanUnavailable(Exception):
    """The scanner could not be reached; the scan is retried."""


class Scanner(Protocol):
    engine: str

    def scan(self, key: str, path: Path) -> ScanVerdict:
        """Scan the stored blob ``key``; ``path`` is a local copy for scanners that need the bytes."""


class NoScanner:
    """Development only: marks files clean without scanning. Production settings refuse it."""

    engine = "none"

    def scan(self, key: str, path: Path) -> ScanVerdict:
        return ScanVerdict("CLEAN", self.engine, "Not scanned: no scanner configured (development)")


@lru_cache(maxsize=1)
def get_scanner() -> Scanner:
    cfg = settings.FORTUNEX
    engine = cfg.get("DOCUMENT_SCANNER", "none")
    if engine == "none":
        return NoScanner()
    if engine == "defender":
        from fortunex.platform.documents.scanning.defender import DefenderScanner

        return DefenderScanner()
    if engine == "clamd":
        from fortunex.platform.documents.scanning.clamd import ClamdScanner

        return ClamdScanner(cfg.get("CLAMD_HOST", "localhost"), int(cfg.get("CLAMD_PORT", 3310)))
    raise ImproperlyConfigured(f"DOCUMENT_SCANNER must be 'defender', 'clamd' or 'none', not {engine!r}")


def reset_scanner_cache() -> None:
    get_scanner.cache_clear()

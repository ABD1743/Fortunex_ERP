"""OCR port: text for images and scanned PDF pages."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True, slots=True)
class OcrPage:
    no: int  # 1-based page number in the source file
    text: str


class OcrUnavailable(Exception):
    """OCR failed for a reason that may pass (service busy, network); retried by the worker."""


class OcrService(Protocol):
    engine: str

    def read(self, path: Path, content_type: str, pages: list[int] | None = None) -> list[OcrPage]:
        """Text of the given 1-based pages (all pages when None)."""


@lru_cache(maxsize=1)
def get_ocr() -> OcrService | None:
    """The configured OCR service, or None when OCR is off (scanned pages are then reported)."""
    cfg = settings.FORTUNEX
    engine = cfg.get("DOCUMENT_OCR", "none")
    if engine == "none":
        return None
    if engine == "azure":
        from fortunex.platform.documents.ocr.azure import AzureReadOcr

        return AzureReadOcr(cfg.get("DOCUMENT_OCR_ENDPOINT", ""))
    raise ImproperlyConfigured(f"DOCUMENT_OCR must be 'azure' or 'none', not {engine!r}")


def reset_ocr_cache() -> None:
    get_ocr.cache_clear()

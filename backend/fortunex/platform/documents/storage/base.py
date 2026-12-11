"""Blob storage port. Files are content-addressed: the key is derived from the SHA-256, never from
the file name, so names cannot reach the storage layer and identical content is stored once."""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

KEY = re.compile(r"^(sha256/[0-9a-f]{2}/[0-9a-f]{64}|derived/[0-9a-f]{64}/[a-z0-9.]{1,40})$")
TEXT_FORMAT = "text.v1.json"


class StorageError(Exception):
    """The store could not be reached or refused the operation (temporary)."""


def content_key(sha256: str) -> str:
    return check_key(f"sha256/{sha256[:2]}/{sha256}")


def text_key(sha256: str) -> str:
    return check_key(f"derived/{sha256}/{TEXT_FORMAT}")


def check_key(key: str) -> str:
    if not KEY.match(key):
        raise ValueError(f"Invalid storage key: {key!r}")
    return key


class BlobStore(Protocol):
    engine: str

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        """Store ``path`` under ``key``. Content-addressed keys make a second put a no-op."""

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    def exists(self, key: str) -> bool: ...

    def download_to(self, key: str, path: Path) -> None: ...

    def get_bytes(self, key: str) -> bytes: ...

    def chunks(self, key: str) -> Iterator[bytes]:
        """Stream the blob (downloads)."""

    def tags(self, key: str) -> dict[str, str]:
        """Blob index tags (the Defender for Storage verdict lives there); {} where unsupported."""

    def delete(self, key: str) -> None: ...


@lru_cache(maxsize=1)
def get_store() -> BlobStore:
    cfg = settings.FORTUNEX
    engine = cfg.get("DOCUMENT_STORAGE", "local")
    if engine == "local":
        from fortunex.platform.documents.storage.local import LocalBlobStore

        return LocalBlobStore(
            Path(cfg.get("DOCUMENT_LOCAL_ROOT") or Path(settings.BASE_DIR) / "var" / "documents")
        )
    if engine == "azure":
        from fortunex.platform.documents.storage.azure import AzureBlobStore

        return AzureBlobStore(
            cfg.get("DOCUMENT_STORAGE_ACCOUNT_URL", ""), cfg.get("DOCUMENT_CONTAINER", "documents")
        )
    raise ImproperlyConfigured(f"DOCUMENT_STORAGE must be 'local' or 'azure', not {engine!r}")


def reset_store_cache() -> None:
    get_store.cache_clear()

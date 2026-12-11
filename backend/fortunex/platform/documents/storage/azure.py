"""Azure Blob Storage through the managed identity (Storage Blob Data Contributor). The container
is private; the account accepts traffic from the application subnet only."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from django.core.exceptions import ImproperlyConfigured

from fortunex.platform.documents.storage.base import StorageError, check_key


class AzureBlobStore:
    engine = "azure"

    def __init__(self, account_url: str, container: str, credential: Any = None) -> None:
        if not account_url.startswith("https://"):
            raise ImproperlyConfigured("DOCUMENT_STORAGE_ACCOUNT_URL must be the https blob endpoint")
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient

        self._service = BlobServiceClient(account_url, credential=credential or DefaultAzureCredential())
        self._container = self._service.get_container_client(container)

    def _blob(self, key: str) -> Any:
        return self._container.get_blob_client(check_key(key))

    def _call(self, fn, *args: Any, **kwargs: Any) -> Any:
        from azure.core.exceptions import AzureError, ResourceNotFoundError

        try:
            return fn(*args, **kwargs)
        except ResourceNotFoundError as exc:
            raise StorageError("The file is not in storage") from exc
        except AzureError as exc:
            raise StorageError(f"Blob storage: {type(exc).__name__}") from exc

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        from azure.core.exceptions import ResourceExistsError
        from azure.storage.blob import ContentSettings

        blob = self._blob(key)
        with open(path, "rb") as data:
            try:
                self._call(
                    blob.upload_blob,
                    data,
                    overwrite=False,
                    max_concurrency=2,
                    content_settings=ContentSettings(content_type=content_type),
                )
            except StorageError as exc:
                if not isinstance(exc.__cause__, ResourceExistsError):
                    raise

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        from azure.storage.blob import ContentSettings

        self._call(
            self._blob(key).upload_blob,
            data,
            overwrite=True,
            content_settings=ContentSettings(content_type=content_type),
        )

    def exists(self, key: str) -> bool:
        return bool(self._call(self._blob(key).exists))

    def download_to(self, key: str, path: Path) -> None:
        with open(path, "wb") as out:
            stream = self._call(self._blob(key).download_blob, max_concurrency=2)
            self._call(stream.readinto, out)

    def get_bytes(self, key: str) -> bytes:
        stream = self._call(self._blob(key).download_blob)
        return bytes(self._call(stream.readall))

    def chunks(self, key: str) -> Iterator[bytes]:
        stream = self._call(self._blob(key).download_blob)
        yield from stream.chunks()

    def tags(self, key: str) -> dict[str, str]:
        return dict(self._call(self._blob(key).get_blob_tags) or {})

    def delete(self, key: str) -> None:
        try:
            self._call(self._blob(key).delete_blob)
        except StorageError as exc:
            if "not in storage" not in str(exc):
                raise

"""Azure AI Document Intelligence, ``prebuilt-read`` model, through the managed identity
(role Cognitive Services User). The file is sent as bytes; nothing is kept by the service."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests
from django.core.exceptions import ImproperlyConfigured

from fortunex.platform.documents.ocr.base import OcrPage, OcrUnavailable

API_VERSION = "2024-11-30"
SCOPE = "https://cognitiveservices.azure.com/.default"
MAX_WAIT_SECONDS = 180
TIMEOUT = (5, 60)


class AzureReadOcr:
    engine = "azure-document-intelligence"

    def __init__(
        self, endpoint: str, credential: Any = None, session: requests.Session | None = None
    ) -> None:
        parts = urlsplit(endpoint)
        if parts.scheme != "https" or not parts.netloc:
            raise ImproperlyConfigured(
                "DOCUMENT_OCR_ENDPOINT must be the https endpoint of Document Intelligence"
            )
        self.endpoint = f"https://{parts.netloc}"
        if credential is None:
            from azure.identity import DefaultAzureCredential

            credential = DefaultAzureCredential()
        self._credential = credential
        self._session = session or requests.Session()

    def _headers(self) -> dict[str, str]:
        try:
            token = self._credential.get_token(SCOPE).token
        except Exception as exc:  # azure-identity raises several types
            raise OcrUnavailable(f"No token for Document Intelligence: {type(exc).__name__}") from exc
        return {"Authorization": f"Bearer {token}"}

    def read(self, path: Path, content_type: str, pages: list[int] | None = None) -> list[OcrPage]:
        url = f"{self.endpoint}/documentintelligence/documentModels/prebuilt-read:analyze"
        params = {"api-version": API_VERSION}
        if pages:
            params["pages"] = ",".join(str(p) for p in sorted(set(pages)))
        try:
            with open(path, "rb") as body:
                started = self._session.post(
                    url,
                    params=params,
                    data=body,
                    headers={**self._headers(), "Content-Type": "application/octet-stream"},
                    timeout=TIMEOUT,
                )
        except requests.RequestException as exc:
            raise OcrUnavailable(f"Document Intelligence not reachable: {type(exc).__name__}") from exc
        if started.status_code != 202:
            raise OcrUnavailable(f"Document Intelligence refused the file: HTTP {started.status_code}")
        operation = started.headers.get("Operation-Location", "")
        if urlsplit(operation).netloc != urlsplit(self.endpoint).netloc:
            raise OcrUnavailable("Document Intelligence returned an unexpected operation address")
        return self._poll(operation)

    def _poll(self, operation: str) -> list[OcrPage]:
        deadline = time.monotonic() + MAX_WAIT_SECONDS
        while time.monotonic() < deadline:
            try:
                reply = self._session.get(operation, headers=self._headers(), timeout=TIMEOUT)
            except requests.RequestException as exc:
                raise OcrUnavailable(f"Document Intelligence not reachable: {type(exc).__name__}") from exc
            if reply.status_code != 200:
                raise OcrUnavailable(f"Document Intelligence: HTTP {reply.status_code}")
            body = reply.json()
            status = body.get("status")
            if status == "succeeded":
                return [
                    OcrPage(
                        int(p.get("pageNumber", i + 1)),
                        "\n".join(line.get("content", "") for line in p.get("lines", [])),
                    )
                    for i, p in enumerate(body.get("analyzeResult", {}).get("pages", []))
                ]
            if status == "failed":
                error = body.get("error", {}).get("message", "failed")
                raise OcrUnavailable(f"Document Intelligence could not read the file: {error}"[:300])
            wait = reply.headers.get("Retry-After", "2")
            time.sleep(min(max(float(wait) if wait.replace(".", "", 1).isdigit() else 2.0, 1.0), 10.0))
        raise OcrUnavailable("Document Intelligence did not finish in time")

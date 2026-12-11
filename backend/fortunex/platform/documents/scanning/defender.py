"""Microsoft Defender for Storage on-upload malware scanning.

Defender scans every blob written to the account and records its verdict in the blob index tag
``Malware Scanning scan result``: ``No threats found`` or ``Malicious``. Until the tag appears
the verdict is PENDING and the worker asks again a minute later (guide §2).
"""

from __future__ import annotations

from pathlib import Path

from fortunex.platform.documents.scanning.base import ScanUnavailable, ScanVerdict
from fortunex.platform.documents.storage.base import StorageError, get_store

RESULT_TAG = "Malware Scanning scan result"
TIME_TAG = "Malware Scanning scan time UTC"
CLEAN = "No threats found"
MALICIOUS = "Malicious"


class DefenderScanner:
    engine = "defender"

    def scan(self, key: str, path: Path) -> ScanVerdict:
        try:
            tags = get_store().tags(key)
        except StorageError as exc:
            raise ScanUnavailable(str(exc)) from exc
        result = tags.get(RESULT_TAG, "")
        when = tags.get(TIME_TAG, "")
        if result == CLEAN:
            return ScanVerdict(
                "CLEAN", self.engine, f"No threats found ({when})" if when else "No threats found"
            )
        if result == MALICIOUS:
            return ScanVerdict("INFECTED", self.engine, "Malware found by Microsoft Defender for Storage")
        if result:
            # e.g. "Error" or "Not scanned": treat as unavailable so the worker retries, then fails safe
            raise ScanUnavailable(f"Defender verdict: {result}")
        return ScanVerdict("PENDING", self.engine)

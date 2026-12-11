"""ClamAV daemon (``clamd``) over TCP with the INSTREAM command, for local and on-premises use."""

from __future__ import annotations

import re
import socket
import struct
from pathlib import Path

from fortunex.platform.documents.scanning.base import ScanUnavailable, ScanVerdict

CHUNK = 64 * 1024
_FOUND = re.compile(r"^stream: (.+) FOUND$")


class ClamdScanner:
    engine = "clamav"

    def __init__(self, host: str, port: int, timeout: float = 120.0) -> None:
        self.host, self.port, self.timeout = host, port, timeout

    def scan(self, key: str, path: Path) -> ScanVerdict:
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.sendall(b"zINSTREAM\0")
                with open(path, "rb") as f:
                    while chunk := f.read(CHUNK):
                        sock.sendall(struct.pack("!L", len(chunk)) + chunk)
                sock.sendall(struct.pack("!L", 0))
                reply = b""
                while not reply.endswith(b"\0"):
                    part = sock.recv(4096)
                    if not part:
                        break
                    reply += part
        except OSError as exc:
            raise ScanUnavailable(f"ClamAV not reachable: {exc}") from exc
        answer = reply.rstrip(b"\0").decode("utf-8", "replace").strip()
        if answer == "stream: OK":
            return ScanVerdict("CLEAN", self.engine, "No threats found")
        found = _FOUND.match(answer)
        if found:
            return ScanVerdict("INFECTED", self.engine, f"Malware found: {found.group(1)}"[:300])
        raise ScanUnavailable(f"ClamAV: {answer[:200] or 'no answer'}")

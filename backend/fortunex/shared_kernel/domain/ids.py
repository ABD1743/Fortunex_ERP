"""Identifier generation.

Fortunex uses UUIDv7 (RFC 9562) primary keys: globally unique across companies, safe to
generate in any process (web, workers, mobile sync, migration jobs) and time-ordered, so new
rows append to the end of B-tree indexes instead of scattering like UUIDv4.
"""

from __future__ import annotations

import os
import threading
import time
import uuid

_lock = threading.Lock()
_last_ms = 0
_counter = 0


def new_id() -> uuid.UUID:
    """Return a new UUIDv7, monotonic within this process.

    Layout: 48-bit Unix epoch milliseconds | version 7 | 12-bit counter | variant | 62 random bits.
    The 12-bit counter (seeded randomly each millisecond) keeps IDs created in the same
    millisecond strictly increasing.
    """
    global _last_ms, _counter
    with _lock:
        now_ms = time.time_ns() // 1_000_000
        if now_ms > _last_ms:
            _last_ms = now_ms
            _counter = int.from_bytes(os.urandom(2), "big") & 0x07FF  # leave headroom for increments
        else:
            _counter += 1
            if _counter > 0x0FFF:  # counter exhausted: borrow the next millisecond
                _last_ms += 1
                _counter = 0
        ms, counter = _last_ms, _counter

    rand_b = int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76
    value |= counter << 64
    value |= 0b10 << 62
    value |= rand_b
    return uuid.UUID(int=value)


def id_timestamp_ms(value: uuid.UUID) -> int:
    """Milliseconds since the Unix epoch embedded in a UUIDv7."""
    if value.version != 7:
        raise ValueError("Not a UUIDv7")
    return value.int >> 80

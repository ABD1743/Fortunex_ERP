"""What business modules may use of the access module."""

from __future__ import annotations

from fortunex.platform.access.directory import CustomerSource, set_customer_source

__all__ = ["CustomerSource", "set_customer_source"]

"""Per-request execution context.

Holds who is acting and which companies they may see. Set once per request (or job) by the
platform and read anywhere without passing it through every call. It is backed by a
``ContextVar`` so it is safe for threads and asyncio tasks alike.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RequestContext:
    correlation_id: str
    user_id: UUID | None = None
    group_id: UUID | None = None
    company_ids: tuple[UUID, ...] = field(default_factory=tuple)
    active_company_id: UUID | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    channel: str = "api"  # api | job | migration | system

    @property
    def is_authenticated(self) -> bool:
        return self.user_id is not None

    def can_access_company(self, company_id: UUID) -> bool:
        return company_id in self.company_ids


_current: ContextVar[RequestContext | None] = ContextVar("fortunex_request_context", default=None)


def current_context() -> RequestContext | None:
    return _current.get()


@contextmanager
def use_context(ctx: RequestContext) -> Iterator[RequestContext]:
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)

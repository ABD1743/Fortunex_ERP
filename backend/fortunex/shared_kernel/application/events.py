"""In-process domain events.

A module publishes an event when something other modules may react to has happened (an
approval step was assigned, a sale order was approved …). Subscribers run synchronously,
**inside the publisher's transaction**: a subscriber that writes (the notification outbox, a
document status change) commits or rolls back together with the change that caused it, so no
event is ever lost or delivered for a change that did not happen. Subscribers must therefore be
quick and must not call external services; work that talks to the outside world goes through the
transactional outbox and the worker.

Modules subscribe in their ``AppConfig.ready()``. Event classes are frozen dataclasses deriving
from :class:`DomainEvent`; subscribing to a base class receives its subclasses as well.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import RLock
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def name(self) -> str:
        return type(self).__name__


Handler = Callable[[Any], None]

_handlers: dict[type[DomainEvent], list[Handler]] = defaultdict(list)
_lock = RLock()


def subscribe[E: DomainEvent](event_type: type[E], handler: Callable[[E], None]) -> None:
    """Register ``handler`` for ``event_type`` and its subclasses. Registering twice is a no-op."""
    with _lock:
        handlers = _handlers[event_type]
        if handler not in handlers:
            handlers.append(handler)


def unsubscribe(event_type: type[DomainEvent], handler: Handler) -> None:
    with _lock:
        if handler in _handlers.get(event_type, []):
            _handlers[event_type].remove(handler)


def publish(event: DomainEvent) -> None:
    """Deliver ``event`` to every subscriber, in registration order.

    A failing subscriber propagates its exception, rolling back the publisher's transaction:
    an event either has all its effects or none.
    """
    with _lock:
        targets = [h for cls in type(event).__mro__ for h in _handlers.get(cls, [])]
    for handler in targets:
        logger.debug("Delivering %s to %s", event.name, getattr(handler, "__qualname__", handler))
        handler(event)

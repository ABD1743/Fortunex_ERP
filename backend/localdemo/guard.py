"""Where the local demo may run: a development server that only this computer can reach."""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable, Mapping

LOOPBACK_NAMES = frozenset({"localhost", "127.0.0.1", "[::1]"})
#: Set by Azure App Service, Container Apps, Functions and Kubernetes.
CLOUD_VARIABLES = (
    "WEBSITE_INSTANCE_ID",
    "CONTAINER_APP_NAME",
    "FUNCTIONS_WORKER_RUNTIME",
    "KUBERNETES_SERVICE_HOST",
)


def problems(*, debug: bool, allowed_hosts: Iterable[str], environ: Mapping[str, str]) -> list[str]:
    out = [] if debug else ["DEBUG is off: this is not a development server."]
    return out + reachable_from_outside(allowed_hosts=allowed_hosts, environ=environ)


def reachable_from_outside(*, allowed_hosts: Iterable[str], environ: Mapping[str, str]) -> list[str]:
    out = []
    others = sorted(set(allowed_hosts) - LOOPBACK_NAMES)
    if others:
        out.append(f"ALLOWED_HOSTS has names other computers use: {', '.join(others)}.")
    cloud = [name for name in CLOUD_VARIABLES if environ.get(name)]
    if cloud:
        out.append(f"This is a cloud host ({', '.join(cloud)} is set).")
    return out


def is_loopback(address: str | None) -> bool:
    try:
        return ipaddress.ip_address((address or "").strip()).is_loopback
    except ValueError:
        return False

"""The permission catalogue: every module declares the permissions its code checks.

A module declares them in its own ``permissions.py``, which the access module imports at start-up::

    EDIT_PARTIES = declare(
        "masters.edit_parties",
        "Create and change parties",
        "Buyers, brands, factories and suppliers with their addresses and profiles.",
        default_roles=("MERCHANT", "COMMERCIAL_HEAD"),
    )

``declare`` returns the code, so views use the constant. ``manage.py sync_permissions`` copies the
catalogue to ``adm.permission``, where roles refer to it. ``default_roles`` are applied once, when
a code first appears; administrators own the roles after that.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from fortunex.shared_kernel.application.authorization import PERMISSION_PATTERN

ROLE_CODE_LENGTH = 30


class PermissionKind(StrEnum):
    VIEW = "VIEW"  # read
    WORK = "WORK"  # daily entry and changes
    ADMIN = "ADMIN"  # settings and control


class PermissionLevel(StrEnum):
    COMPANY = "COMPANY"  # counts in the company it was granted for
    GROUP = "GROUP"  # changes data shared by all companies: needs a grant for all companies


@dataclass(frozen=True, slots=True)
class PermissionDef:
    code: str
    label: str
    description: str
    kind: PermissionKind
    level: PermissionLevel
    is_sensitive: bool
    default_roles: frozenset[str]

    @property
    def module(self) -> str:
        return self.code.partition(".")[0]


_declared: dict[str, PermissionDef] = {}


def declare(
    code: str,
    label: str,
    description: str = "",
    *,
    kind: PermissionKind = PermissionKind.WORK,
    level: PermissionLevel = PermissionLevel.COMPANY,
    is_sensitive: bool = False,
    default_roles: tuple[str, ...] = (),
) -> str:
    """Add a permission to the catalogue and return its code."""
    if not PERMISSION_PATTERN.match(code) or len(code) > 80:
        raise ValueError(f"Invalid permission code: {code!r}")
    if not label.strip() or len(label) > 120 or len(description) > 300:
        raise ValueError(f"{code}: label (1-120 characters) or description (at most 300) is not valid")
    entry = PermissionDef(code, label, description, kind, level, is_sensitive, frozenset(default_roles))
    if _declared.setdefault(code, entry) != entry:
        raise ValueError(f"Permission {code} is declared twice with different settings")
    return code


def declared_permissions() -> dict[str, PermissionDef]:
    """The catalogue by code (a copy)."""
    return dict(_declared)

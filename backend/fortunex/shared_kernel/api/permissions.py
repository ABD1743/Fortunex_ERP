"""DRF permission classes backed by :mod:`fortunex.shared_kernel.application.authorization`."""

from __future__ import annotations

from typing import Any

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request

from fortunex.shared_kernel.application.authorization import PERMISSION_PATTERN, has_permission
from fortunex.shared_kernel.application.context import current_context


def requires_permission(permission: str, *, safe_methods_open: bool = False) -> type[BasePermission]:
    """Build a permission class that requires ``permission``.

    With ``safe_methods_open`` any authenticated user may read (GET/HEAD/OPTIONS) and the
    permission is needed only to change data.
    """
    if not PERMISSION_PATTERN.match(permission):
        raise ValueError(f"Invalid permission code: {permission!r}")

    class _RequiresPermission(BasePermission):
        message = f"You need the '{permission}' permission for this action."

        def has_permission(self, request: Request, view: Any) -> bool:
            ctx = current_context()
            if ctx is None or not ctx.is_authenticated:
                return False
            if safe_methods_open and request.method in SAFE_METHODS:
                return True
            return has_permission(ctx, permission, company_id=ctx.active_company_id)

    _RequiresPermission.__name__ = f"Requires_{permission.replace('.', '_')}"
    return _RequiresPermission

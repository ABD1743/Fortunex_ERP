"""OpenAPI description of the bearer-token security scheme (Entra ID access tokens)."""

from __future__ import annotations

from typing import Any

from drf_spectacular.extensions import OpenApiAuthenticationExtension


class EntraBearerScheme(OpenApiAuthenticationExtension):
    target_class = "fortunex.platform.identity.api.authentication.RequestContextAuthentication"
    name = "EntraIdBearer"

    def get_security_definition(self, auto_schema: Any) -> dict[str, Any]:
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": (
                "Microsoft Entra ID access token for the Fortunex ERP API (scope access_as_user). "
                "Send X-Company-Id to choose the active company."
            ),
        }

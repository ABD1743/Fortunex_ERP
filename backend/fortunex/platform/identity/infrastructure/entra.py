"""Validation of Microsoft Entra ID (v2.0) access tokens.

The web and mobile apps sign users in with MSAL and call the API with a bearer token issued for
the "Fortunex ERP API" app registration. This module checks, in order:

1. the token is a JWT signed with RS256 by a key published in the tenant's JWKS;
2. issuer is ``{authority}/{tenant}/v2.0`` and ``tid`` is our tenant (no other tenants);
3. audience is one of the configured API audiences;
4. ``exp``/``nbf``/``iat`` are valid (60 s clock-skew leeway);
5. the token carries the required delegated scope, or an application role for daemons;
6. ``oid`` is present (it is the stable user key; e-mail can change).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import jwt
from jwt import PyJWKClient

from fortunex.shared_kernel.domain.errors import AuthenticationRequired

KeyResolver = Callable[[str], Any]


class InvalidToken(AuthenticationRequired):
    code = "invalid_token"
    default_message = "The access token is invalid or expired."


@dataclass(frozen=True, slots=True)
class EntraIdentity:
    object_id: UUID
    tenant_id: UUID
    email: str | None
    name: str | None
    scopes: frozenset[str]
    roles: frozenset[str]
    claims: Mapping[str, Any]


class EntraTokenValidator:
    LEEWAY_SECONDS = 60

    def __init__(
        self,
        *,
        tenant_id: str,
        audiences: list[str],
        required_scope: str,
        authority_host: str = "https://login.microsoftonline.com",
        key_resolver: KeyResolver | None = None,
        jwks_cache_seconds: int = 3600,
    ) -> None:
        if not tenant_id or not audiences:
            raise ValueError("tenant_id and audiences are required")
        self.tenant_id = tenant_id.lower()
        self.audiences = audiences
        self.required_scope = required_scope
        self.issuer = f"{authority_host.rstrip('/')}/{self.tenant_id}/v2.0"
        if key_resolver is None:
            jwks = PyJWKClient(
                f"{authority_host.rstrip('/')}/{self.tenant_id}/discovery/v2.0/keys",
                cache_keys=True,
                lifespan=jwks_cache_seconds,
                timeout=5,
            )
            key_resolver = lambda token: jwks.get_signing_key_from_jwt(token).key  # noqa: E731
        self._resolve_key = key_resolver

    def validate(self, token: str) -> EntraIdentity:
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256":
                raise InvalidToken("Unsupported token algorithm.")
            key = self._resolve_key(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                key=key,
                algorithms=["RS256"],
                audience=self.audiences,
                issuer=self.issuer,
                leeway=self.LEEWAY_SECONDS,
                options={"require": ["exp", "iat", "nbf", "iss", "aud", "oid", "tid"]},
            )
        except InvalidToken:
            raise
        except jwt.ExpiredSignatureError as exc:
            raise InvalidToken("The access token has expired.", code="token_expired") from exc
        except (jwt.PyJWTError, ValueError, KeyError) as exc:
            raise InvalidToken() from exc

        if str(claims.get("tid", "")).lower() != self.tenant_id:
            raise InvalidToken("The token was issued for another tenant.")

        scopes = frozenset(str(claims.get("scp", "")).split())
        roles = frozenset(claims.get("roles", []) or [])
        if self.required_scope not in scopes and not roles:
            raise InvalidToken(
                "The token does not grant access to the Fortunex ERP API.", code="insufficient_scope"
            )

        try:
            object_id = UUID(str(claims["oid"]))
            tenant = UUID(str(claims["tid"]))
        except ValueError as exc:
            raise InvalidToken() from exc

        email = claims.get("preferred_username") or claims.get("email") or claims.get("upn")
        return EntraIdentity(
            object_id=object_id,
            tenant_id=tenant,
            email=str(email).lower() if email else None,
            name=claims.get("name"),
            scopes=scopes,
            roles=roles,
            claims=claims,
        )

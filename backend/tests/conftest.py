"""Shared fixtures.

Unit tests (tests/unit) need no database. Integration tests (tests/integration, marker
``postgres``) need a PostgreSQL 16+ server reachable with the DB_* variables; the test user must
be able to create databases and roles (CI uses the postgres superuser).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

TENANT_ID = "11111111-1111-1111-1111-111111111111"
AUDIENCE = "api://fortunex-erp-test"
ISSUER = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"


@pytest.fixture(scope="session")
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def other_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def make_token(rsa_key: rsa.RSAPrivateKey) -> Callable[..., str]:
    def _make(key: Any = None, alg: str = "RS256", **overrides: Any) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "tid": TENANT_ID,
            "oid": "22222222-2222-2222-2222-222222222222",
            "preferred_username": "Merchant@Fortunex.example",
            "name": "Test Merchant",
            "scp": "access_as_user",
            "iat": now,
            "nbf": now,
            "exp": now + 3600,
        }
        for k, v in overrides.items():
            if v is None:
                claims.pop(k, None)
            else:
                claims[k] = v
        return jwt.encode(claims, key or rsa_key, algorithm=alg, headers={"kid": "test-key"})

    return _make

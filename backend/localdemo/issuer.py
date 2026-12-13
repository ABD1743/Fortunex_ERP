"""A stand-in for Microsoft Entra ID on this PC (framework-free).

It signs the same kind of token (RS256, the same claims), with a key that is made on this PC and
never leaves it. The API's own ``EntraTokenValidator`` checks it: signature, issuer, tenant,
audience, times and scope.
"""

from __future__ import annotations

import base64
import os
import time
from hashlib import sha256
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from localdemo.people import Person

LIFETIME = 8 * 3600


def _b64(number: int) -> str:
    raw = number.to_bytes((number.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class LocalIssuer:
    def __init__(self, key_file: Path, *, issuer: str, tenant_id: str, audience: str, scope: str) -> None:
        self._key = self._load_or_create(key_file)
        self.issuer, self.tenant_id, self.audience, self.scope = issuer, tenant_id, audience, scope
        public = self._key.public_key().public_numbers()
        self.key_id = sha256(f"{public.n}:{public.e}".encode()).hexdigest()[:24]

    @staticmethod
    def _load_or_create(path: Path) -> rsa.RSAPrivateKey:
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            pem = key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            part = path.with_suffix(".part")
            part.write_bytes(pem)
            os.replace(part, path)
        loaded = serialization.load_pem_private_key(path.read_bytes(), password=None)
        if not isinstance(loaded, rsa.RSAPrivateKey):
            raise ValueError(f"{path.name} is not an RSA key; delete it and start again.")
        return loaded

    def jwks(self) -> dict[str, Any]:
        public = self._key.public_key().public_numbers()
        return {
            "keys": [
                {
                    "kty": "RSA",
                    "use": "sig",
                    "alg": "RS256",
                    "kid": self.key_id,
                    "n": _b64(public.n),
                    "e": _b64(public.e),
                }
            ]
        }

    def token(self, person: Person, *, now: int | None = None) -> tuple[str, int]:
        """(access token, when it expires as a Unix time)"""
        issued = int(time.time()) if now is None else now
        claims = {
            "iss": self.issuer,
            "aud": self.audience,
            "tid": self.tenant_id,
            "oid": str(person.object_id),
            "preferred_username": person.email,
            "name": person.name,
            "scp": self.scope,
            "iat": issued,
            "nbf": issued,
            "exp": issued + LIFETIME,
        }
        token = jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": self.key_id})
        return token, issued + LIFETIME

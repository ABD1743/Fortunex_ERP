"""Encryption of single columns (bank account numbers …), authenticated and with key rotation.

``FIELD_ENCRYPTION_KEYS`` holds one or more Fernet keys, comma separated. The first encrypts; all of
them decrypt. To rotate, put a new key first and keep the old ones until every value was saved
again. In Azure the keys come from Key Vault; a lost key means the values must be typed again.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings

from fortunex.shared_kernel.domain.errors import BusinessRuleViolation


class FieldEncryptionUnavailable(BusinessRuleViolation):
    code = "field_encryption_unavailable"
    default_message = (
        "Account numbers cannot be stored or shown: the server has no valid encryption key. "
        "Ask the administrator to set FIELD_ENCRYPTION_KEYS."
    )


def _cipher() -> MultiFernet:
    keys = settings.FORTUNEX["FIELD_ENCRYPTION_KEYS"]
    if not keys:
        raise FieldEncryptionUnavailable()
    try:
        return MultiFernet([Fernet(key) for key in keys])
    except ValueError as exc:
        raise FieldEncryptionUnavailable() from exc


def encrypt(text: str) -> bytes:
    return _cipher().encrypt(text.encode())


def decrypt(value: bytes | memoryview) -> str:
    try:
        return _cipher().decrypt(bytes(value)).decode()
    except InvalidToken as exc:
        raise FieldEncryptionUnavailable() from exc

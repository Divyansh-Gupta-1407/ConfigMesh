"""Passwords, random tokens and the encryption of sensitive values."""

import hashlib
import json
import secrets
from collections.abc import Sequence
from threading import BoundedSemaphore
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.errors import EncryptionError

# Argon2id with the settings recommended by OWASP. Deliberately slow and memory-hungry,
# so that stolen hashes are expensive to guess.
_hasher = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)
# Many simultaneous logins must not use up the server's memory.
_hashing = BoundedSemaphore(4)


def hash_password(password: str) -> str:
    with _hashing:
        return _hasher.hash(password)


# Compared when there is no real hash, so that an unknown email takes as long to
# reject as a wrong password and does not reveal which accounts exist.
_DUMMY_HASH = hash_password(secrets.token_urlsafe())


def verify_password(password: str, password_hash: str | None) -> bool:
    with _hashing:
        try:
            _hasher.verify(password_hash or _DUMMY_HASH, password)
        except VerifyMismatchError:
            return False
    return password_hash is not None


def new_token(prefix: str) -> str:
    """Return an unguessable token. The prefix shows what it is, also to secret scanners."""
    return f"{prefix}_{secrets.token_hex(32)}"


def hash_token(token: str) -> str:
    """Tokens are random and long, so unlike passwords they need no slow hash."""
    return hashlib.sha256(token.encode()).hexdigest()


class ValueCipher:
    """Encrypts sensitive flag values before they are stored in PostgreSQL.

    The first key encrypts; all keys can decrypt, so a new key can be put in front.
    """

    def __init__(self, keys: Sequence[str]) -> None:
        self._fernet = MultiFernet([Fernet(key) for key in keys]) if keys else None

    @property
    def is_available(self) -> bool:
        return self._fernet is not None

    def encrypt(self, value: Any) -> str:
        if self._fernet is None:
            raise EncryptionError("No encryption key is configured")
        return self._fernet.encrypt(json.dumps(value).encode()).decode()

    def decrypt(self, token: str) -> Any:
        if self._fernet is None:
            raise EncryptionError("No encryption key is configured")
        try:
            return json.loads(self._fernet.decrypt(token))
        except InvalidToken:
            raise EncryptionError("The key of a sensitive value is missing") from None

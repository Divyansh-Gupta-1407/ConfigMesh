import pytest
from cryptography.fernet import Fernet

from app.core.errors import EncryptionError
from app.core.secrets import ValueCipher, hash_password, new_token, verify_password


def test_password_hashing() -> None:
    first, second = hash_password("a long password"), hash_password("a long password")
    assert first != second
    assert first.startswith("$argon2id$")
    assert verify_password("a long password", first)
    assert not verify_password("another password", first)
    assert not verify_password("a long password", None)


def test_tokens_are_long_and_different() -> None:
    first, second = new_token("cms"), new_token("cms")
    assert first != second
    assert len(first) == len("cms_") + 64


@pytest.mark.parametrize("value", ["text", 1, 1.5, {"a": [True, None]}, ["ü"]])
def test_encrypted_value_returns_unchanged(value: object) -> None:
    cipher = ValueCipher([Fernet.generate_key().decode()])
    encrypted = cipher.encrypt(value)
    assert encrypted != cipher.encrypt(value), "equal values cannot be recognized"
    assert cipher.decrypt(encrypted) == value
    with pytest.raises(EncryptionError):
        ValueCipher([Fernet.generate_key().decode()]).decrypt(encrypted)

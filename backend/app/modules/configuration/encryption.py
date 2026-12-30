"""Gives endpoints the cipher for sensitive values."""

from typing import Annotated

from fastapi import Depends, Request

from app.core.secrets import ValueCipher


def _get_cipher(request: Request) -> ValueCipher:
    cipher: ValueCipher = request.app.state.cipher
    return cipher


CipherDep = Annotated[ValueCipher, Depends(_get_cipher)]

"""AES-256-GCM con PBKDF2-SHA256: el mismo sobre que `engine/state.mjs` y la app."""

import base64
import json
import os
import re
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ITERATIONS = 210_000
ITERATION_RANGE = range(100_000, 5_000_001)


class DecryptError(Exception):
    """Clave incorrecta o fichero manipulado."""


def normalise(passphrase: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", passphrase or "").upper()


def _key(passphrase: str, salt: bytes, iterations: int) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
    return kdf.derive(normalise(passphrase).encode())


def encrypt(value: Any, passphrase: str) -> dict[str, Any]:
    if not normalise(passphrase):
        raise ValueError("falta la clave")
    salt, iv = os.urandom(16), os.urandom(12)
    plain = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    sealed = AESGCM(_key(passphrase, salt, ITERATIONS)).encrypt(iv, plain, None)

    def b64(data: bytes) -> str:
        return base64.b64encode(data).decode()

    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITERATIONS, "salt": b64(salt), "iv": b64(iv), "ct": b64(sealed)}


def decrypt(envelope: Any, passphrase: str) -> Any:
    try:
        iterations = int(envelope["iter"])
        if iterations not in ITERATION_RANGE:
            raise DecryptError("parámetros de cifrado no admitidos")
        salt, iv, sealed = (base64.b64decode(envelope[k], validate=True) for k in ("salt", "iv", "ct"))
        plain = AESGCM(_key(passphrase, salt, iterations)).decrypt(iv, sealed, None)
        return json.loads(plain)
    except InvalidTag as error:
        raise DecryptError("clave incorrecta o fichero manipulado") from error
    except (KeyError, TypeError, ValueError) as error:
        raise DecryptError("el fichero no es un estado cifrado válido") from error

"""Web Push estándar: cifrado aes128gcm (RFC 8291) y firma VAPID (RFC 8292). Port de `engine/webpush.mjs`.

La dirección de un dispositivo sirve para escribirle: no aparece en errores ni en registros.
"""

import base64
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SUBJECT = "https://kateston23.github.io/centinela-app/"
TTL = 86_400
RECORD_SIZE = 4096
Urgency = Literal["normal", "high"]


@dataclass(frozen=True)
class Result:
    ok: bool
    gone: bool = False  # la suscripción ya no existe: hay que olvidarla
    error: str = ""


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def public_key(jwk: dict[str, str]) -> str:
    return b64url(b"\x04" + unb64url(jwk["x"]) + unb64url(jwk["y"]))


def _hmac(key: bytes, data: bytes) -> bytes:
    mac = hmac.HMAC(key, hashes.SHA256())
    mac.update(data)
    return mac.finalize()


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def encrypt(subscription: dict[str, Any], payload: bytes) -> bytes:
    """Un solo registro, con clave efímera y sal nuevas en cada aviso."""
    theirs = unb64url(subscription["keys"]["p256dh"])
    auth = unb64url(subscription["keys"]["auth"])
    ephemeral = ec.generate_private_key(ec.SECP256R1())
    ours = _point(ephemeral.public_key())
    secret = ephemeral.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    ikm = _hmac(_hmac(auth, secret), b"WebPush: info\0" + theirs + ours + b"\x01")
    salt = os.urandom(16)
    prk = _hmac(salt, ikm)
    key = _hmac(prk, b"Content-Encoding: aes128gcm\0\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\0\x01")[:12]
    sealed = AESGCM(key).encrypt(nonce, payload + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(ours)]) + ours + sealed


def vapid_header(endpoint: str, jwk: dict[str, str], *, now: float | None = None) -> str:
    parts = urlsplit(endpoint)
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(now or time.time()) + 12 * 3600, "sub": SUBJECT}
    token = ".".join(b64url(json.dumps(x, separators=(",", ":")).encode()) for x in ({"typ": "JWT", "alg": "ES256"}, claims))
    numbers = ec.EllipticCurvePublicNumbers(
        int.from_bytes(unb64url(jwk["x"]), "big"), int.from_bytes(unb64url(jwk["y"]), "big"), ec.SECP256R1())
    key = ec.EllipticCurvePrivateNumbers(int.from_bytes(unb64url(jwk["d"]), "big"), numbers).private_key()
    r, s = decode_dss_signature(key.sign(token.encode(), ec.ECDSA(hashes.SHA256())))
    signature = b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={token}.{signature}, k={public_key(jwk)}"


def send(
    subscription: dict[str, Any], message: dict[str, str], jwk: dict[str, str], *, client: httpx.Client,
    urgency: Urgency = "normal",
) -> Result:
    try:
        endpoint = str(subscription["endpoint"])
        if urlsplit(endpoint).scheme != "https":
            return Result(False, error="dirección no segura")
        body = encrypt(subscription, json.dumps(message, ensure_ascii=False).encode())
        headers = {
            "TTL": str(TTL), "Urgency": urgency, "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream", "Authorization": vapid_header(endpoint, jwk),
        }
        response = client.post(endpoint, headers=headers, content=body)
    except (httpx.HTTPError, httpx.InvalidURL, KeyError, ValueError, TypeError) as error:
        return Result(False, error=f"no se pudo enviar ({type(error).__name__})")
    if 200 <= response.status_code < 300:
        return Result(True)
    return Result(False, gone=response.status_code in (404, 410), error=f"HTTP {response.status_code}")

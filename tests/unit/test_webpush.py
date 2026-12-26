"""El cifrado se comprueba con un receptor independiente (`http-ece`) y contra la v1."""

import base64
import json
import os
from typing import Any

import http_ece
import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from centinela.notify import webpush
from tests.helpers_v1 import v1


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Device:
    """Un móvil inventado: sus claves y cómo descifra."""

    def __init__(self, endpoint: str = "https://push.example.com/send/abc") -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        public = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.sub = {"endpoint": endpoint, "keys": {"p256dh": b64(public), "auth": b64(self.auth)}}

    def read(self, body: bytes) -> Any:
        plain = http_ece.decrypt(body, private_key=self.key, auth_secret=self.auth, version="aes128gcm")
        return json.loads(plain)


def vapid() -> dict[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    numbers = key.private_numbers()
    return {"kty": "EC", "crv": "P-256", "x": b64(numbers.public_numbers.x.to_bytes(32, "big")),
            "y": b64(numbers.public_numbers.y.to_bytes(32, "big")), "d": b64(numbers.private_value.to_bytes(32, "big"))}


MESSAGE = {"title": "Buenos días · cartera +0,8 %", "body": "AAA +1,2 %", "tag": "sunrise", "url": "./"}


def test_an_independent_receiver_reads_what_we_encrypt() -> None:
    device = Device()
    body = webpush.encrypt(device.sub, json.dumps(MESSAGE, ensure_ascii=False).encode())
    assert device.read(body) == MESSAGE
    assert webpush.encrypt(device.sub, b"{}") != webpush.encrypt(device.sub, b"{}")  # clave y sal nuevas


def test_public_key_matches_the_one_v1_gives_to_the_phone() -> None:
    jwk = vapid()
    assert webpush.public_key(jwk) == v1("vapidpublic", jwk)


def test_vapid_header_is_signed_for_that_service_only() -> None:
    jwk = vapid()
    header = webpush.vapid_header("https://push.example.com/send/abc", jwk, now=1_000_000)
    token, key = header.removeprefix("vapid t=").split(", k=")
    head, claims, signature = token.split(".")
    data = json.loads(unb64(claims))
    assert data["aud"] == "https://push.example.com" and 0 < data["exp"] - 1_000_000 <= 24 * 3600
    raw = unb64(signature)
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(key))
    public.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                  f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


@pytest.mark.parametrize(("status", "ok", "gone"), [(201, True, False), (410, False, True), (404, False, True),
                                                    (500, False, False)])
def test_send_reports_delivery(status: int, ok: bool, gone: bool) -> None:
    device, seen = Device(), []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = webpush.send(device.sub, MESSAGE, vapid(), client=client)
    assert (result.ok, result.gone) == (ok, gone)
    (request,) = seen
    assert request.headers["content-encoding"] == "aes128gcm" and request.headers["ttl"] == "86400"
    assert device.read(request.content) == MESSAGE


def test_network_errors_and_bad_endpoints_do_not_leak_the_address() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route to {request.url}")

    device = Device()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        failed = webpush.send(device.sub, MESSAGE, vapid(), client=client)
        insecure = webpush.send(Device("http://push.example.com/x").sub, MESSAGE, vapid(), client=client)
        broken = webpush.send({"endpoint": "https://push.example.com/x", "keys": {}}, MESSAGE, vapid(), client=client)
    for result in (failed, insecure, broken):
        assert not result.ok and "push.example.com" not in result.error

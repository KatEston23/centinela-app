"""El repositorio es público: ningún fichero versionado puede llevar claves, correos ni datos locales."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SECRET_PATTERNS = {
    "clave privada": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----\s*[A-Za-z0-9+/]{20}"),
    "token de GitHub": re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}"),
    "clave de API": re.compile(r"\bsk-[A-Za-z0-9_-]{32,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{35}\b"),
    "secreto literal": re.compile(
        r"(?i)\b(?:PWA_KEY|REVX_API_KEY|REVX_PRIVATE_KEY|VAPID_JWK|NTFY_TOPIC)\s*[:=]\s*['\"][A-Za-z0-9+/=_-]{8,}['\"]"
    ),
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "users.noreply.github.com")
# Sufijos que el patrón confunde con un dominio (ficheros tipo icon@2x.png).
NOT_DOMAINS = (".png", ".jpg", ".svg", ".webp")


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout
    return [p for p in out.split("\0") if p]


def find_leaks(text: str) -> list[str]:
    leaks = [name for name, rx in SECRET_PATTERNS.items() if rx.search(text)]
    for email in EMAIL.findall(text):
        domain = email.rsplit("@", 1)[1].lower()
        if domain not in ALLOWED_EMAIL_DOMAINS and not domain.endswith(NOT_DOMAINS):
            leaks.append("correo")
            break
    return leaks


def test_no_local_folders_are_tracked() -> None:
    bad = [p for p in tracked_files() if p.split("/")[0] in ("trader", "out")]
    assert bad == []


def test_no_secrets_or_emails_in_tracked_files() -> None:
    found: dict[str, list[str]] = {}
    for rel in tracked_files():
        path = ROOT / rel
        if not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data[:4096]:
            continue
        leaks = find_leaks(data.decode("utf-8", errors="replace"))
        if leaks:
            found[rel] = leaks
    assert found == {}


def test_detector_catches_planted_leaks() -> None:
    planted_mail = "alguien" + "@" + "correo-real.ie"
    planted_key = "sk-" + "a" * 40
    assert find_leaks(planted_mail) == ["correo"]
    assert find_leaks(planted_key) == ["clave de API"]
    assert find_leaks("you@example.com y bot@users.noreply.github.com") == []

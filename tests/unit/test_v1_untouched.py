"""La v1 sigue en producción: esta rama no puede cambiar sus rutas hasta la fase 9.

Se compara contra el punto en que la rama salió de ``main`` (merge-base), porque ``main``
avanza solo (la rutina de noticias escribe ``ai/notes.json`` varias veces al día).
"""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
V1_PATHS = [
    "engine", "ai",
    "web/*.html", "web/*.js", "web/*.css", "web/*.webmanifest", "web/icons",
    ".github/workflows/centinela.yml", ".github/workflows/regime.yml",
]


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)


def test_v1_paths_unchanged_since_branching() -> None:
    base = git("merge-base", "origin/main", "HEAD").stdout.strip()
    if not base:
        pytest.fail("No encuentro origin/main: en CI hace falta fetch-depth: 0")
    diff = git("diff", "--name-only", base, "--", *V1_PATHS)
    assert diff.returncode == 0, diff.stderr
    assert diff.stdout.split() == []

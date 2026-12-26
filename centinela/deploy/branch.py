"""Ramas que guardan datos cifrados: un solo commit, sin tocar el árbol de trabajo.

Un fallo al leer nunca se interpreta como «no hay nada»: así es como se borra un estado.
"""

import os
import subprocess
import tempfile
from pathlib import Path

WRITABLE_PREFIXES = ("v2-", "backup/")
IDENTITY = {
    "GIT_AUTHOR_NAME": "centinela-bot", "GIT_AUTHOR_EMAIL": "centinela-bot@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "centinela-bot", "GIT_COMMITTER_EMAIL": "centinela-bot@users.noreply.github.com",
}


class BranchError(Exception):
    pass


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, check=False,
                          env={**os.environ, **(env or {})})


def _must(repo: Path, *args: str, env: dict[str, str] | None = None) -> bytes:
    done = _git(repo, *args, env=env)
    if done.returncode != 0:
        raise BranchError(f"git {args[0]} falló ({done.returncode})")
    return done.stdout


def head(repo: Path, name: str) -> str | None:
    """Commit de la rama en el remoto; None solo si el remoto confirma que no existe."""
    done = _git(repo, "ls-remote", "--exit-code", "--heads", "origin", f"refs/heads/{name}")
    if done.returncode == 0:
        return done.stdout.decode().split()[0]
    if done.returncode == 2:
        return None
    raise BranchError(f"no puedo consultar la rama {name}")


def fetch(repo: Path, name: str, into: Path) -> str | None:
    """Copia los ficheros de la rama en `into`. Devuelve su commit, o None si no existe."""
    commit = head(repo, name)
    if commit is None:
        return None
    _must(repo, "fetch", "-q", "--depth=1", "origin", name)
    into.mkdir(parents=True, exist_ok=True)
    for entry in _must(repo, "ls-tree", "-r", "-z", "--name-only", commit).decode().split("\0"):
        if not entry:
            continue
        target = into / entry
        if not target.resolve().is_relative_to(into.resolve()):
            raise BranchError("ruta no permitida en la rama")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_must(repo, "show", f"{commit}:{entry}"))
    return commit


def save(repo: Path, name: str, folder: Path, *, expected: str | None) -> None:
    """Sustituye la rama por un único commit con `folder`, solo si nadie la movió desde que se leyó."""
    if not name.startswith(WRITABLE_PREFIXES):
        raise BranchError(f"rama protegida: {name}")
    if not folder.is_dir() or not any(p.is_file() for p in folder.rglob("*")):
        raise BranchError("no hay nada que guardar")
    with tempfile.TemporaryDirectory() as temporary:
        env = {"GIT_INDEX_FILE": str(Path(temporary) / "index"), **IDENTITY}
        git_dir = _must(repo, "rev-parse", "--absolute-git-dir").decode().strip()
        _must(folder, "--git-dir", git_dir, "--work-tree", str(folder.resolve()), "add", "-A", "-f", ".", env=env)
        tree = _must(repo, "write-tree", env=env).decode().strip()
        commit = _must(repo, "commit-tree", tree, "-m", "Datos cifrados v2", env=env).decode().strip()
    _must(repo, "push", "-q", f"--force-with-lease=refs/heads/{name}:{expected or ''}", "origin",
          f"{commit}:refs/heads/{name}")


def backup(repo: Path, name: str, file: Path) -> bool:
    """Copia de seguridad de un fichero cifrado. Si la rama ya existe no se toca (devuelve False)."""
    if head(repo, name) is not None:
        return False
    with tempfile.TemporaryDirectory() as temporary:
        (Path(temporary) / file.name).write_bytes(file.read_bytes())
        save(repo, name, Path(temporary), expected=None)
    return True

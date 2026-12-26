"""Universo de símbolos desde `config/universe.toml`."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from centinela.data.bars import Kind
from centinela.paths import CONFIG


@dataclass(frozen=True)
class Instrument:
    symbol: str
    kind: Kind
    currency: str
    core: bool  # ETF amplio o cripto grande: menos sesgo de supervivencia


def load(path: Path = CONFIG / "universe.toml") -> list[Instrument]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    out: list[Instrument] = []
    groups: tuple[tuple[Kind, str], ...] = (("equity", "stocks"), ("crypto", "others"))
    for kind, rest in groups:
        section = data[kind]
        for symbol in section["core"]:
            out.append(Instrument(symbol, kind, section["currency"], core=True))
        for symbol in section[rest]:
            out.append(Instrument(symbol, kind, section["currency"], core=False))
    return out

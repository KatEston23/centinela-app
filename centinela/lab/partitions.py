"""Particiones por fecha, iguales para todos los símbolos. Una vez fijadas no se mueven."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import numpy as np

from centinela.data.bars import Bars
from centinela.lab.gates import PartitionConfig

Name = Literal["train", "validation", "holdout"]


@dataclass(frozen=True)
class Partitions:
    train_end: str
    validation_end: str

    def indices(self, bars: Bars, name: Name) -> tuple[int, int]:
        """Rango [inicio, fin) de las velas de esa partición."""
        days = bars.frame.index.to_numpy().astype("datetime64[D]")
        a = int(np.searchsorted(days, np.datetime64(self.train_end), side="right"))
        b = int(np.searchsorted(days, np.datetime64(self.validation_end), side="right"))
        return {"train": (0, a), "validation": (a, b), "holdout": (b, len(days))}[name]


def build(universe: dict[str, Bars], config: PartitionConfig) -> Partitions:
    days = np.unique(np.concatenate([b.frame.index.to_numpy().astype("datetime64[D]") for b in universe.values()]))
    first = int(len(days) * config.train)
    second = int(len(days) * (config.train + config.validation))
    return Partitions(str(days[first - 1]), str(days[second - 1]))


def load_or_create(path: Path, universe: dict[str, Bars], config: PartitionConfig) -> Partitions:
    if path.exists():
        return Partitions(**json.loads(path.read_text(encoding="utf-8")))
    partitions = build(universe, config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(partitions), indent=1) + "\n", encoding="utf-8")
    return partitions

"""Caché Parquet, un fichero por símbolo, escrito de forma atómica."""

import json
import os
import re
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from centinela.data.bars import Bars

META_KEY = b"centinela"


def path_for(symbol: str, folder: Path) -> Path:
    return folder / (re.sub(r"[^A-Za-z0-9._-]", "_", symbol) + ".parquet")


def write(bars: Bars, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(bars.frame, preserve_index=True)
    meta = {"symbol": bars.symbol, "currency": bars.currency, "kind": bars.kind, "dropped_rows": bars.dropped_rows}
    table = table.replace_schema_metadata({**(table.schema.metadata or {}), META_KEY: json.dumps(meta).encode()})
    target = path_for(bars.symbol, folder)
    temporary = target.with_suffix(".tmp")
    pq.write_table(table, temporary)
    os.replace(temporary, target)
    return target


def read(symbol: str, folder: Path) -> Bars | None:
    target = path_for(symbol, folder)
    if not target.exists():
        return None
    table = pq.read_table(target)
    meta = json.loads(table.schema.metadata[META_KEY])
    return Bars(
        symbol=meta["symbol"], currency=meta["currency"], kind=meta["kind"],
        frame=table.to_pandas(), dropped_rows=meta["dropped_rows"],
    )

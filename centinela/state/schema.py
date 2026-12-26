"""Estado privado de la v2. Solo existe cifrado."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra="allow")


class Row(Model):
    d: str
    t: str = ""
    k: str
    q: float | None = None
    p: float | None = None
    tot: float | None = None
    cur: str = "USD"
    fx: float | None = None


class Ledger(Model):
    rows: list[Row]
    file_name: str | None = None
    imported_at: str | None = None
    modified_at: str | None = None  # fecha del fichero de origen


class State(Model):
    v: Literal[2] = 2
    at: str = ""
    ledger: Ledger | None = None
    robot_ledger: Ledger | None = None
    crypto: dict[str, Any] | None = None
    watch: list[dict[str, Any]] = Field(default_factory=list)
    manual: list[dict[str, Any]] = Field(default_factory=list)
    ticker_map: dict[str, str] = Field(default_factory=dict)
    equity_history: dict[str, float] = Field(default_factory=dict)  # fecha → patrimonio en EUR
    signal_choices: dict[str, str] = Field(default_factory=dict)  # respuestas a enlaces ambiguos
    portfolio: dict[str, Any] | None = None  # calculado al publicar
    pnl: dict[str, Any] | None = None  # extracto de ganancias y pérdidas, para contrastar
    drive: dict[str, Any] | None = None  # marcas de la sincronización
    push: dict[str, Any] | None = None  # dispositivos dados de alta en la v2 y avisos ya enviados
    v1_extra: dict[str, Any] = Field(default_factory=dict)

    def movement_count(self) -> int:
        return sum(len(x.rows) for x in (self.ledger, self.robot_ledger) if x is not None)

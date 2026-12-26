"""Esquema cerrado de recetas. Nada de expresiones ni código: solo bloques conocidos."""

from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

MAX_PARAMS = 4

Ref = Annotated[str, Field(pattern=r"^\$[a-z_]+$")]
Count = Annotated[int, Field(ge=1, le=1000)] | Ref
Positive = Annotated[float, Field(gt=0, le=100)] | Ref
Share = Annotated[float, Field(gt=0, lt=1)] | Ref
Real = float | Ref


class RecipeError(Exception):
    pass


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Param(Model):
    value: float
    min: float
    max: float
    integer: bool = False

    @model_validator(mode="after")
    def in_range(self) -> "Param":
        if not self.min <= self.value <= self.max:
            raise ValueError("valor fuera de rango")
        return self


class CloseAboveSma(Model):
    block: Literal["close_above_sma"]
    n: Count


class CloseBelowSma(Model):
    block: Literal["close_below_sma"]
    n: Count


class SmaCrossUp(Model):
    block: Literal["sma_cross_up"]
    fast: Count
    slow: Count


class SmaRising(Model):
    block: Literal["sma_rising"]
    n: Count
    bars: Count


class BreakoutHigh(Model):
    """Cierre por encima del máximo de las `n` velas anteriores (canal de Donchian)."""

    block: Literal["breakout_high"]
    n: Count


class RsiBelow(Model):
    block: Literal["rsi_below"]
    n: Count
    level: Positive


class MomentumAbove(Model):
    block: Literal["momentum_above"]
    lookback: Count
    skip: Count
    minimum: Real = 0.0


class MonthStart(Model):
    block: Literal["month_start"]


class Pullback(Model):
    """Ayer cerró bajo su media de `n` y hoy cierra sobre el máximo de ayer."""

    block: Literal["pullback"]
    n: Count


class ConsecutiveDown(Model):
    block: Literal["consecutive_down"]
    n: Count


class VolumeAbove(Model):
    block: Literal["volume_above"]
    n: Count
    ratio: Positive


class BbSqueezeBreakout(Model):
    """Bandas estrechas ayer (percentil bajo de su anchura) y hoy cierre sobre la banda alta."""

    block: Literal["bb_squeeze_breakout"]
    n: Count
    k: Positive
    lookback: Count
    pct: Share


BLOCK_MODELS = (
    CloseAboveSma, CloseBelowSma, SmaCrossUp, SmaRising, BreakoutHigh, RsiBelow,
    MomentumAbove, MonthStart, Pullback, ConsecutiveDown, VolumeAbove, BbSqueezeBreakout,
)
Block = Annotated[
    CloseAboveSma | CloseBelowSma | SmaCrossUp | SmaRising | BreakoutHigh | RsiBelow
    | MomentumAbove | MonthStart | Pullback | ConsecutiveDown | VolumeAbove | BbSqueezeBreakout,
    Field(discriminator="block"),
]


class AtrLevel(Model):
    type: Literal["atr"]
    n: Count
    mult: Positive


class PercentLevel(Model):
    type: Literal["percent"]
    pct: Share


class RTarget(Model):
    type: Literal["r_multiple"]
    r: Positive


Level = Annotated[AtrLevel | PercentLevel, Field(discriminator="type")]
Target = Annotated[RTarget | PercentLevel, Field(discriminator="type")]


class Exit(Model):
    stop: Level  # obligatorio: no hay receta sin stop
    target: Target | None = None
    trailing: Level | None = None
    max_bars: Count | None = None


class Recipe(Model):
    id: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=600)
    markets: tuple[Literal["equity", "crypto"], ...] = ("equity", "crypto")
    params: dict[str, Param] = Field(default_factory=dict)
    entry: tuple[Block, ...] = Field(min_length=1)
    filters: tuple[Block, ...] = ()
    exit: Exit

    @model_validator(mode="after")
    def check_params(self) -> "Recipe":
        if len(self.params) > MAX_PARAMS:
            raise ValueError(f"más de {MAX_PARAMS} parámetros libres")
        used = _references(self.model_dump(exclude={"params"}))
        if missing := used - set(self.params):
            raise ValueError(f"parámetros sin declarar: {sorted(missing)}")
        if unused := set(self.params) - used:
            raise ValueError(f"parámetros sin usar: {sorted(unused)}")
        for name, param in self.params.items():
            if param.min <= 0:
                raise ValueError(f"{name}: el rango debe ser positivo")
        return self


def _references(node: Any) -> set[str]:
    if isinstance(node, str):
        return {node[1:]} if node.startswith("$") else set()
    if isinstance(node, dict):
        return set().union(*(_references(v) for v in node.values()), set())
    if isinstance(node, list | tuple):
        return set().union(*(_references(v) for v in node), set())
    return set()


def parse(data: Any) -> Recipe:
    try:
        return Recipe.model_validate(data)
    except ValidationError as error:
        raise RecipeError(str(error)) from error


def load(path: Path) -> Recipe:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise RecipeError(f"{path.name}: YAML no válido ({error})") from error
    return parse(data)


def load_all(folder: Path) -> list[Recipe]:
    recipes = [load(p) for p in sorted(folder.glob("*.yaml"))]
    ids = [r.id for r in recipes]
    if len(ids) != len(set(ids)):
        raise RecipeError("hay recetas con el mismo id")
    return recipes

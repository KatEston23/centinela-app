"""Órdenes que tocan datos privados. Los registros de Actions son públicos."""

import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from centinela.portfolio.revolut_csv import StatementError
from centinela.state.publish import PublishError

KeyOption = Annotated[str, typer.Option(envvar="CENTINELA_KEY", help="Clave del estado (mejor por variable de entorno)",
                                        show_default=False)]
NewKeyOption = Annotated[str, typer.Option(envvar="CENTINELA_KEY_NEW", show_default=False,
                                           help="Solo al cambiar de clave: se cifra con esta")]


def keys(current: str, new: str = "") -> list[str]:
    """La primera cifra; para descifrar vale cualquiera (igual que la v1)."""
    return [k for k in (new, current) if k]


def fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(2)


@contextmanager
def quiet() -> Iterator[None]:
    """Errores previstos con su mensaje; los imprevistos, solo tipo y línea (el mensaje puede llevar datos)."""
    try:
        yield
    except (typer.Exit, typer.Abort):
        raise
    except (PublishError, StatementError) as error:
        raise fail(str(error)) from None
    except Exception as error:
        last = traceback.extract_tb(error.__traceback__)[-1]
        typer.echo(f"error inesperado: {type(error).__name__} en {Path(last.filename).name}:{last.lineno}", err=True)
        raise typer.Exit(3) from None

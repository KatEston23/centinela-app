# Estado de Centinela v2

**Fase actual:** 2 cerrada (indicadores y recetas).

## Qué funciona
- Fase 0: paquete `centinela`, CI `v2-ci.yml` en verde, higiene del repo y v1 intacta.
- Fase 1: descarga de Yahoo con reintentos, ajuste por splits y dividendos, control de calidad y caché Parquet.
- Fase 2: indicadores causales, 12 bloques cerrados, 6 recetas en `strategies/` con su idea y fuente en `ideas/`.

## Decisiones
- «La v1 no cambia» se comprueba contra el punto en que la rama salió de `main` (`main` avanza solo).
- `.gitignore`: `data/` pasa a `/data/` para no ignorar `centinela/data/`.

## Cómo ejecutarlo
```bash
uv sync                 # Python 3.12
uv run ruff check . && uv run mypy && uv run pytest
```
- 2026-12-26: el plan cambió en la rama (GitHub Pages, Revolut Metal, sin dinero ficticio: seguimiento sobre la cartera real). Se sigue la versión nueva.

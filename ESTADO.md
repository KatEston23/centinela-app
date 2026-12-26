# Estado de Centinela v2

**Fase actual:** 8 (app), con la 7b cerrada.

## Qué funciona
- Fase 0: paquete `centinela`, CI `v2-ci.yml` en verde, higiene del repo y v1 intacta.
- Fase 1: descarga de Yahoo con reintentos, ajuste por splits y dividendos, control de calidad y caché Parquet.
- Fase 2: indicadores causales, 12 bloques cerrados, 6 recetas en `strategies/` con su idea y fuente en `ideas/`.
- Fase 3: motor A y motor B independiente (coinciden en 500 series), costes Revolut Metal en `config/costs.toml`, cartera con caja + posiciones = patrimonio, métricas.
- Fase 4: embudo F0-F7, registro encadenado, `v2-lab.yml`. Primera ejecución real (47 símbolos, 2016-2026): 6 recetas, **0 supervivientes** (2 mueren en F1, 1 en F2, 3 en F5). Ver `lab/results/run-summary.md`.
- Fase 5: tamaño por riesgo, límites y freno, divisas, simulación por bloques de 10.000 caminos.
- Fase 6: `centinela scan` (tubería con motivo de cada bloqueo, simulación a 15 velas, régimen, agenda) y `centinela track` (señales de supervivientes en % y R, idempotente; enlace con compras reales y F8). Hoy no hay supervivientes: el seguimiento está vacío.
- Fase 7: lector de extractos (igual que `parser.mjs`), Revolut X solo lectura, Robo-Advisor, cifrado compatible con `state.mjs`, migrador v1→v2 y órdenes `centinela portfolio` / `build-state`. Probado solo con datos sintéticos.
- Fase 7b: `centinela drive` trae extractos y P&L del puente de Drive (solo lectura), calcula comisiones, resultado realizado (también de posiciones cerradas) y lo contrasta con el P&L. Probado con datos inventados y puente simulado; **no** contra el puente real.
- Fase 8: app en `app/` (Preact, lightweight-charts), con demostración, sin conexión y sin terceros.

## Decisiones
- «La v1 no cambia» se comprueba contra el punto en que la rama salió de `main` (`main` avanza solo).
- `.gitignore`: `data/` pasa a `/data/` para no ignorar `centinela/data/`.

## Cómo ejecutarlo
```bash
uv sync                 # Python 3.12
uv run ruff check . && uv run mypy && uv run pytest
uv run centinela lab --fetch      # necesita acceso a Yahoo (en Actions: cambiar lab/request.json)
uv run centinela scan && uv run centinela track
CENTINELA_KEY=... uv run centinela portfolio --statement extracto.csv
CENTINELA_KEY=... uv run centinela build-state --fetch
```
- 2026-12-26: el plan cambió en la rama (GitHub Pages, Revolut Metal, sin dinero ficticio: seguimiento sobre la cartera real). Se sigue la versión nueva.
- Salida por tiempo en la apertura de la vela `entrada + N`; si la apertura salta el objetivo, se vende a la apertura.
- Comisión mínima de 1 € ponderada sobre una orden de 400 € (`reference_notional`); por debajo pesa más.
- Las 10 órdenes gratuitas de Metal se asignan después, a las primeras del mes; los motores calculan siempre con comisión.
- Walk-forward: los parámetros de cada receta son fijos (no se reoptimizan); la validación se divide en 5 ventanas consecutivas.
- Las particiones quedan fijadas en `lab/partitions.json` (entrenamiento hasta 2022-12-24, validación hasta 2025-06-24).
- 5 criptos quedaron fuera de la primera ejecución por velas imposibles o huecos en Yahoo (ADA, DOGE, AVAX, LTC, DOT). No se han relajado los controles.
- El test de sobreajuste usa una ventaja que solo existe en el entrenamiento; una receta al azar sin parámetros moría en F5, no en F2/F4.
- El plan y la v1 llaman al seguimiento «papel»; el paquete es `centinela/tracking/` (sin cuenta ficticia).
- Escáner: stop a 2 ATR, objetivo a 2R, liquidez mínima 5 M (acciones) / 1 M (cripto) de media de 20 velas. Son detecciones, no estrategias validadas, y la app lo dice.
- Una compra real se enlaza si cae en la fecha de entrada o hasta 2 días hábiles después; si encaja con varias señales (o hay compras en dos días), se pregunta.
- Si al nuevo estado le faltan movimientos respecto al anterior, no se publica.
- El patrimonio y el freno solo se anotan cuando todos los valores tienen precio.

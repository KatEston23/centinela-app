# Laboratorio: última ejecución

- Generado: 2026-12-26T00:42:59+00:00 · commit `091f43c`
- Datos: 47 símbolos, 2016-12-26 → 2026-12-24
- Excluidos: ADA-EUR (impossible_ohlc (vela imposible el 2022-09-29)), DOGE-EUR (impossible_ohlc (vela imposible el 2019-12-25)), AVAX-EUR (gap (faltan 69 días tras 2020-07-14)), LTC-EUR (impossible_ohlc (vela imposible el 2018-06-14)), DOT-EUR (impossible_ohlc (vela imposible el 2023-11-03))
- Pruebas en el registro: 138

## Embudo

| Filtro | Entran | Pasan |
|---|---|---|
| F0 Validez | 6 | 6 |
| F1 Entrenamiento | 6 | 4 |
| F2 Datos no vistos | 4 | 3 |
| F3 Costes | 3 | 3 |
| F4 Estabilidad | 3 | 3 |
| F5 Azar | 3 | 0 |
| F6 Reserva final | 0 | 0 |
| F7 Comprar y mantener | 0 | 0 |

## Estrategias

- **Ruptura Donchian de 20 días** — descartada en F5: p = 0,076 frente al azar; Sharpe deflactado 1,00 con 138 pruebas
- **Momento de 12-1 meses** — descartada en F5: p = 0,551 frente al azar; Sharpe deflactado 1,00 con 138 pruebas
- **Retroceso en tendencia** — descartada en F1: 1296 operaciones, esperanza -0,20 %, factor de beneficio 0,93
- **RSI(2) en tendencia** — descartada en F1: 1776 operaciones, esperanza -0,41 %, factor de beneficio 0,81
- **Cruce de tendencia** — descartada en F5: p = 0,362 frente al azar; Sharpe deflactado 0,87 con 138 pruebas
- **Compresión de volatilidad** — descartada en F2: 328 operaciones, esperanza 0,69 %, 40 % de ventanas positivas

Supervivientes: ninguna (es un resultado válido).

El universo son empresas que existen hoy, así que estos resultados salen mejores de lo que habrían sido en la realidad. Rentabilidades pasadas simuladas: no prometen nada.

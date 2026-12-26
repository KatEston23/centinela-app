# Centinela v2 · Plan de ejecución

## 1. Qué es y de dónde sale

Un embudo: **idea → regla → prueba → seguimiento en vivo → decisión humana**, más el escáner, la cartera y los avisos que ya tenía la v1.

| Fuente | Qué hace | Qué copiamos | Qué no |
|---|---|---|---|
| **@jessepbuilds** («Jarvis») | Agentes leen vídeos, papers y código; las ideas pasan a reglas; un motor las prueba vela a vela; un filtro descarta el 99,7 %; papel; límites fijos | Embudo con contadores, banco de ideas, recetas con bloques, filtros en orden (datos no vistos → costes → estabilidad → batir al azar), segundo motor independiente, revisión de operaciones, panel «Espera tu decisión», registro de descartes | Futuros intradía, miles de pruebas al día (dispara los falsos positivos), la esfera 3D |
| **@trading.calls** («Night Sniper») | Animación de un bot que compra tokens recién creados en Ethereum. **Sin prueba de que opere de verdad**: ni código, ni explicación; en los comentarios lo llaman «larp» y «nice animation» | La **interfaz**: tubería de etapas con puertas 4/4, tamaño que crece con la cuenta, salida con stop dinámico, estado de cada operación | Comprar tokens nuevos, Banana Gun, claves de monedero |
| **@victorcorral_ia** («Day Trader») | 11 skills de `Jakeschincariol/day-trader-skill` (MIT, commit `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd`) | **Ya instaladas** en `.claude/skills/trader-*`. Se portan al motor las ideas de escáner, salida, simulación, tamaño y riesgo | `trader-broker` queda disponible, pero la app no lo usa |

Las cifras que enseñan esos vídeos son de sus autores y no están verificadas. No se usan como objetivo.

## 2. Supuestos

- Usuario en Irlanda, con Revolut (acciones y ETF) y Revolut X (cripto). La app recomienda; el usuario opera a mano.
- **Velas diarias, operaciones de días a semanas.** GitHub Actions se retrasa y no sirve para intradía. Para un día concreto se usan las skills `trader-*` desde Claude.
- Solo posiciones largas, sin apalancamiento.
- Datos gratuitos de Yahoo: no oficiales, pueden fallar o cambiar.
- **Sin dinero ficticio** (decisión del usuario): no hay cuenta simulada. Tamaños, límites y concentración se calculan sobre su **cartera real**, que solo existe cifrada. Las señales se siguen en % y en R (múltiplos del riesgo) y se enlazan con sus operaciones reales.
- **Plan Revolut Metal.** 10 operaciones de acciones/ETF sin comisión al mes; después, `max(1 €, 0,25 %)` como supuesto prudente (las fuentes no coinciden: por confirmar en la app). Revolut X: 0 % *maker* y 0,09 % *taker*, igual en todos los planes. Cambio de divisa: 0 % en días laborables y 1 % en fin de semana (por confirmar). Siempre se suman horquilla y deslizamiento.
- Todas las cifras de `config/*.toml` son valores iniciales editables.

## 3. Arquitectura

```
ideas/*.yaml ──► strategies/*.yaml ──► motor A ──► filtros ──► seguimiento ──► decisión del usuario
 (propone IA)      (receta cerrada)     motor B      (código)   (diario)
                                       (contraste)      │
datos Yahoo ──► caché Parquet ──────────┘         registro JSONL (solo crece)
Revolut X (lectura) + extractos CSV ──► cartera ──► estado cifrado ──► app (PWA)
```

```
centinela/            paquete Python
  data/               yahoo.py  cache.py  quality.py  universe.py
  indicators/         sma, ema, rsi, atr, donchian, bollinger, volumen (causales)
  strategy/           schema.py (pydantic)  blocks.py  compile.py
  backtest/           engine.py (A)  reference.py (B, bucle simple)  costs.py  metrics.py
  lab/                gates.py  walkforward.py  luck.py  registry.py  run.py
  risk/               sizing.py  limits.py  montecarlo.py
  tracking/           signals_log.py  match_real.py  review.py
  portfolio/          revolut_csv.py  revolutx.py  holdings.py
  signals/            scanner.py  regime.py  alerts.py
  state/              crypto.py  schema.py  migrate_v1.py  publish.py
  cli.py              `centinela scan|lab|track|portfolio|build-state`
config/               costs.toml  gates.toml  limits.toml  universe.toml
ideas/  strategies/   YAML revisables
lab/                  registry.jsonl  results/  (solo datos públicos)
app/                  Vite + Preact + TypeScript + lightweight-charts
tests/                unit/  property/  golden/  integration/  e2e/  fixtures/
.github/workflows/    v2-ci.yml  v2-lab.yml
```

Dependencias Python: numpy, pandas, pyarrow, pydantic, pyyaml, httpx, cryptography, typer. Desarrollo: pytest, hypothesis, ruff, mypy, pytest-cov. Versiones fijadas con `uv.lock`.

**Alternativas descartadas.** Seguir en Node: sin buenas librerías de cálculo, y las skills son Python. `backtrader`/`vectorbt`/`freqtrade`: más funciones, pero más superficie y licencias o dependencias que no hacen falta para velas diarias. Base de datos: ficheros y estado cifrado bastan para un usuario.

## 4. Reglas del laboratorio

**Ejecución.** Señal al cierre de `i`; entrada en la apertura de `i+1`. Si una vela toca stop y objetivo, cuenta el stop. Si abre por debajo del stop, se sale a la apertura (peor precio). Costes en cada lado: comisión, horquilla, cambio de divisa y deslizamiento.

**Particiones por fecha**, iguales para todos los símbolos: entrenamiento 60 %, validación *walk-forward* 25 % y **reserva final 15 %**, que cada estrategia puede usar **una sola vez** (el registro lo impide después).

| Filtro | Pasa si (valores iniciales de `config/gates.toml`) |
|---|---|
| F0 Validez | Receta válida, ≤ 4 parámetros libres, prueba de futuro superada, motores A y B iguales |
| F1 Entrenamiento | ≥ 100 operaciones, esperanza neta > 0, factor de beneficio ≥ 1,15 |
| F2 Datos no vistos | Esperanza neta > 0 en validación, ≥ 60 % de ventanas positivas, ≥ 40 operaciones |
| F3 Costes | Sigue siendo positiva con los costes ×2 **y** sin ninguna operación gratuita |
| F4 Estabilidad | ≥ 70 % de las variantes con parámetros ±20 % son positivas |
| F5 Azar | p < 0,01 frente a 1.000 entradas aleatorias con igual nº de operaciones, duración y costes; *Deflated Sharpe* ≥ 0,95 usando **todas** las pruebas del registro |
| F6 Reserva | Positiva en la reserva final y caída máxima ≤ 1,5 × la de validación |
| F7 Referencia | Mejor rentabilidad/caída máxima que comprar y mantener el mismo universo |
| F8 Seguimiento | ≥ 8 semanas y ≥ 30 señales en vivo, resultado en R dentro del rango 5-95 % simulado. Mientras tanto sus señales se ven con la etiqueta «En prueba» |
| F9 Humano | El usuario pulsa «Aprobar». Aprobar = mostrar sus señales como destacadas, **no** operar |

**Sesgo conocido:** el universo son empresas que existen hoy, así que los resultados salen mejores de lo real. La app lo dice junto a cada resultado, y cada estrategia se prueba además solo con ETF y cripto grandes.

**Límites de riesgo** (`config/limits.toml`): riesgo por operación 0,5 % de la cuenta, pérdida diaria 1,5 %, posición máxima 15 %, cripto total 30 %, 6 posiciones abiertas y freno total con caída del 10 %. Al saltar el freno no se abren posiciones; siempre se puede salir.

## 5. Pantallas (móvil primero)

1. **Hoy** · «Espera tu decisión», avisos, régimen del mercado y agenda.
2. **Mercado** · tubería por candidata: detectada → tendencia → liquidez → noticias → riesgo → lista, con el motivo del bloqueo; detalle con entrada, stop, objetivo, tamaño y simulación.
3. **Cartera** · posiciones, resultado, reparto y concentración.
4. **Laboratorio** · embudo con contadores, motivos de descarte, ficha de estrategia (curva, meses, caída, operaciones) y banco de ideas.
5. **Seguimiento** · señales abiertas y cerradas (en % y R), cuáles siguió el usuario con dinero real y con qué resultado, y revisión una a una con gráfico y «Cumple las reglas / No las cumple».

Cada pantalla tiene estado vacío, de carga, de error y de datos antiguos, con hora de la última actualización. Tema claro y oscuro. Nada de «compra segura» ni rentabilidades prometidas.

## 6. Fases, tests y criterio de cierre

Cada fase acaba con sus tests en verde, commit y push. No se empieza una fase con la anterior en rojo.

### Fase 0 · Base
Paquete, `uv.lock`, ruff, mypy estricto, pytest, `v2-ci.yml` (solo rama de trabajo y PR, sin secretos).
- [ ] CI en verde · [ ] `test_repo_hygiene`: ningún fichero versionado contiene claves, correos ni rutas `trader/` u `out/` · [ ] la v1 no cambia (`git diff origin/main` vacío en sus rutas)

### Fase 1 · Datos
Descarga con reintentos y espera creciente, caché Parquet, ajuste por *splits* y dividendos, control de calidad.
- [ ] Lee los fixtures de `tests/fixtures/market` · [ ] 429/5xx/JSON roto → error claro, nunca datos parciales en silencio · [ ] detecta huecos, duplicados, OHLC imposible y saltos por *split* · [ ] zona horaria y cambio de hora · [ ] cripto 365 días y bolsa 252 · [ ] releer la caché da los mismos datos

### Fase 2 · Indicadores y recetas
Indicadores causales y esquema YAML cerrado: entrada, filtros, salida (stop, objetivo, stop dinámico, tiempo) y parámetros con rango.
- [ ] Valores de referencia calculados a mano · [ ] **prueba de futuro** (hypothesis): cambiar las velas posteriores a `i` no altera nada hasta `i`, para cada bloque · [ ] receta con campo desconocido, sin stop o con > 4 parámetros → rechazada · [ ] no se ejecuta código desde YAML

### Fase 3 · Motor de pruebas
Motor A y motor B escritos por separado: B no importa nada de A.
- [ ] Casos a mano: stop, objetivo, ambos en la misma vela, hueco bajista, salida por tiempo, stop dinámico, última vela · [ ] A = B operación a operación en 500 series aleatorias (tolerancia 1e-9) · [ ] caja + posiciones = patrimonio en cada vela · [ ] más costes nunca mejora el resultado de las mismas operaciones · [ ] métricas contra valores calculados a mano · [ ] misma semilla, mismo resultado

### Fase 4 · Laboratorio
Filtros F0-F7, *walk-forward*, azar, *Deflated Sharpe* y registro JSONL con huella de receta, datos, configuración y commit. `v2-lab.yml` descarga datos en Actions y guarda los resultados en la rama de trabajo.
Seis recetas iniciales: cruce de tendencia, ruptura Donchian de 20 días, retroceso en tendencia, RSI(2) en tendencia, momento de 12-1 meses y compresión de volatilidad.
- [ ] **Control negativo:** 200 estrategias sobre paseos aleatorios → ≤ 2 llegan a F6 · [ ] **control positivo:** serie con ventaja sembrada → pasa F1-F5 · [ ] estrategia sobreajustada a propósito → muere en F2 o F4 · [ ] segundo uso de la reserva → error · [ ] las particiones no se solapan · [ ] el registro no permite borrar ni reescribir · [ ] las seis recetas ejecutadas con datos reales, con su resultado sea el que sea

### Fase 5 · Riesgo y simulación
Tamaño por riesgo, límites, freno y simulación por bloques (10.000 caminos) con probabilidad de objetivo, stop o ninguno.
- [ ] El tamaño nunca supera ningún límite (hypothesis) · [ ] stop ≥ entrada → rechazo · [ ] el freno bloquea entradas y permite salidas · [ ] cambio EUR/USD · [ ] simulación reproducible, probabilidades que suman 1 y coincidencia con un caso de solución conocida · [ ] la skill `trader-timemachine` instalada sigue dando 29,4 / 25,5 / 45,1 % con el fixture de TSLA y semilla 19

### Fase 6 · Escáner y seguimiento
Escáner diario con la tubería, registro idempotente de señales en vivo, enlace con operaciones reales importadas y revisión.
- [ ] Ejecutar dos veces el mismo día no duplica nada · [ ] día sin datos → se recupera al siguiente sin inventar precios · [ ] el seguimiento da lo mismo, en R, que el motor A sobre el mismo periodo · [ ] una operación real se enlaza con su señal por símbolo, sentido y fecha; las ambiguas quedan sin enlazar y se preguntan · [ ] sin cartera cargada no se inventa un capital: se muestra el tamaño en % · [ ] el registro público de señales no revela cuáles siguió el usuario ni importes · [ ] cada bloqueo lleva motivo · [ ] F8 no pasa antes de 8 semanas aunque gane

### Fase 7 · Cartera, estado y migración
Portar el lector de extractos de Revolut, Revolut X en lectura, Robo-Advisor y cifrado. Migrador de la v1.
- [ ] Python descifra lo cifrado por `engine/state.mjs` y al revés, con datos **sintéticos** · [ ] clave errónea o fichero manipulado → error y no se publica · [ ] mismas posiciones que `engine/parser.mjs` con CSV sintéticos (compras, ventas, *split*, dividendos, comisiones) · [ ] fallo al leer el estado → no se sobrescribe nunca · [ ] la migración conserva el número de movimientos y es repetible · [ ] ningún comando de la CLI de Revolut X fuera de una lista de lectura

### Fase 8 · App
PWA estática, estado descifrado en el dispositivo y modo demostración con datos sintéticos.
- [ ] Vitest en lógica y formatos (es-ES) · [ ] Playwright a 390×844 y 1280×800: desbloqueo, clave errónea, 5 pantallas, decisión, revisión, vacío, error y sin conexión · [ ] sin desplazamiento horizontal ni errores en consola · [ ] axe sin fallos graves · [ ] sin peticiones a terceros · [ ] capturas en `docs-v2/screenshots/`

### Fase 9 · Cambio a producción — **PARAR Y PEDIR EL SÍ DEL USUARIO**
Preparar, sin ejecutar: PR, migración real en Actions con copia previa del estado, una semana de v1 y v2 en paralelo, adaptar la rutina de noticias, retirar la v1 y vuelta atrás documentada.

## 7. Banco de ideas con IA (después de la fase 9)
Una rutina propone como mucho 5 ideas por semana en `ideas/*.yaml`, con fuente y regla comprobable, mediante PR. No puede tocar `config/`, `lab/registry.jsonl` ni el motor; un test de CI lo comprueba.

## 8. Riesgos

| Riesgo | Respuesta |
|---|---|
| Ninguna estrategia sobrevive | Resultado válido: la app sigue dando cartera, escáner y riesgo, y lo dice |
| Yahoo cambia o limita | Caché, aviso de datos antiguos y fuente intercambiable |
| Filtrar datos personales en el repo público | Test de higiene, estado cifrado, fixtures sintéticos |
| Sobreajuste por muchas pruebas | Registro completo, *Deflated Sharpe* y reserva de un solo uso |
| Romper la v1 | Rutas intocables hasta la fase 9 y comprobación en CI |

## 9. Decisiones del usuario
Tomadas el 2026-12-26:
1. **La app se verá en GitHub Pages** (`https://kateston23.github.io/centinela-app/`, así que la base de Vite es `/centinela-app/`). Pages está apagado; lo enciende el usuario en Settings → Pages en la fase 9. La rama `gh-pages` guarda hoy el estado de la v1: el cambio debe convivir con él y tener vuelta atrás.
2. **Plan Revolut Metal** (costes en el apartado 2).
3. **Nada de dinero ficticio**: se trabaja sobre la cartera real.

Pendientes: confirmar en la app la comisión tras las 10 operaciones gratuitas, ajustar los límites de riesgo si los iniciales no encajan y dar permiso para la fase 9.

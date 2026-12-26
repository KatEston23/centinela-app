# Estado de Centinela v2

**Fases 0 a 8 (incluida la 7b) terminadas. La 9 está preparada, sin activar: ver `docs-v2/fase9/`.**
El PR hacia `main` incluye solo el ensayo de migración (manual, no escribe nada).
La v1 sigue como estaba; no hay PR, ni despliegue, ni avisos.

## Qué funciona
- **Datos:** Yahoo con reintentos, control de calidad y caché.
- **Laboratorio:** 6 recetas, filtros F0-F7, dos motores, registro que solo crece. Resultado real (2016-2026, 47 símbolos):
  **0 supervivientes** (2 caen en F1, 1 en F2, 3 en F5, el filtro de azar). Detalle en `lab/results/run-summary.md`.
- **Escáner** con tubería y simulación; **seguimiento** de señales en % y R (hoy vacío, al no haber supervivientes).
- **Cartera:** extractos, P&L, Drive (solo lectura), Revolut X (solo lectura), Robo-Advisor, cifrado y migrador de la v1.
- **App** (`app/`): cinco pantallas, demostración, sin conexión, sin terceros. Capturas en `docs-v2/screenshots/`.

## Qué no se ha podido verificar
- El puente de Drive, la CLI de Revolut X y los extractos y el estado **reales**: todo se probó con datos inventados.
- El P&L en español: las tablas se reconocen por su forma, pero no se ha visto uno real.
- La app en un teléfono de verdad (solo Chromium a tamaño móvil; no Safari).
- F8 con señales reales: no hay ninguna estrategia en seguimiento.

## Qué falta (requiere tu sí)
- Activar la fase 9 siguiendo `docs-v2/fase9/README.md`: ensayo, semana en paralelo y sustitución.
- Los avisos al móvil están programados y probados con datos inventados; **no en un móvil real**. Faltan otras
  funciones de la v1 (tabla en ese manual).
- Las decisiones tomadas en la app se guardan solo en el dispositivo.
- Encender GitHub Pages y ajustar la rutina de noticias.

## Cómo ejecutarlo
```bash
uv sync                           # Python 3.12
uv run ruff check . && uv run mypy && uv run pytest
uv run centinela lab --fetch      # necesita Yahoo (en Actions: cambiar lab/request.json)
uv run centinela scan && uv run centinela track
export CENTINELA_KEY=...          # nunca en el repositorio
uv run centinela portfolio --statement extracto.csv [--robot robot.csv] [--revx --fetch]
uv run centinela drive            # DRIVE_BRIDGE_URL y DRIVE_BRIDGE_KEY
uv run centinela build-state --fetch

cd app && npm ci && npm run build && npm test && npm run e2e
npm run preview                   # http://localhost:4173/centinela-app/  («Ver demostración»)
```

## Decisiones tomadas
- «La v1 no cambia» se comprueba contra el punto en que la rama salió de `main`.
- `.gitignore`: `data/` pasa a `/data/` para no ignorar `centinela/data/`.
- Motor: salida por tiempo en la apertura de la vela `entrada + N`; si la apertura salta el objetivo, se vende a la apertura.
- Costes: comisión mínima de 1 € ponderada sobre una orden de 400 €; las 10 gratuitas de Metal se asignan a las primeras del mes. `config/costs.toml` marca lo que está por confirmar.
- Walk-forward con parámetros fijos (no se reoptimizan) y 5 ventanas consecutivas. Particiones fijadas en `lab/partitions.json`.
- 5 criptos fuera (ADA, DOGE, AVAX, LTC, DOT) por velas imposibles o huecos en Yahoo; no se relajaron los controles.
- Control de sobreajuste: ventaja que solo existe en el entrenamiento (una receta al azar sin parámetros caía en F5, no en F2/F4).
- Escáner: stop a 2 ATR, objetivo a 2 R, liquidez mínima 5 M (acciones) o 1 M (cripto). Son detecciones, no estrategias validadas.
- Compra real ↔ señal: misma fecha o hasta 2 días hábiles después; si es ambigua, se pregunta.
- Resultado realizado por lotes (primero en entrar, primero en salir), como el P&L; el coste medio de las posiciones es el de la v1.
- Si el nuevo estado tiene menos movimientos que el anterior, no se publica. El freno solo se calcula con todos los valores con precio.
- La app no recuerda la clave: se pide en cada apertura.

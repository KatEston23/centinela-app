# Fase 9 · Cambio a producción

**Nada de esto está activado.** Las plantillas de `workflows/` no se ejecutan mientras estén en `docs-v2/`.
La única excepción es el ensayo: ya va en `.github/workflows/`, solo se lanza a mano y no escribe nada.
Cada paso es tuyo o necesita tu sí.

## Antes de decidir: lo que la v2 todavía no hace

| Función de la v1 | En la v2 |
|---|---|
| Avisos al móvil | **Sí** (ver abajo) |
| Resumen matinal | Sí, más corto: variación de tu cartera y de cada valor |
| Señales de euforia y pánico (`engine/quant.mjs`) | No (avisa de movimientos fuertes, sin la estadística) |
| Vigilar o quitar valores desde el móvil | No |
| Aviso de nuevas salidas a bolsa | No |
| Alto riesgo y grandes subidas del día | No |
| Titulares cada hora («Última hora») y métricas de valoración | No (solo la rutina de noticias) |
| Excel diario en Drive | No |
| Disponibilidad de cada valor en Revolut | No |

Además, las decisiones que tomes en la app (aprobar, enlazar compras, revisar) se quedan en el dispositivo.

Antes de retirar la v1, repasa la tabla: lo marcado con «No» se pierde.

## Avisos al móvil

Se envían como mucho 3 por pasada, sin importes, cifrados de extremo a extremo:
caída o subida de un 5 % o más en algo que tienes, stop tocado, cruce de la media de 200, noticias que
sugieren vender o reducir, freno de la cartera, señales nuevas en seguimiento y resumen matinal (07-11 h de Dublín).

- **Los móviles que ya reciben avisos de la v1** los seguirán recibiendo al sustituirla, sin hacer nada: la v2
  usa la misma dirección y la misma clave (`VAPID_JWK`). Esto está razonado y probado en local, **no en un móvil real**.
- **Móviles nuevos** (o para probar durante el paralelo): en la app, Hoy → «Avisos en el móvil» → activar, copiar
  el código y pegarlo en Actions → «v2 alta de avisos» (copiar antes `v2-alta-avisos.yml` a `.github/workflows/`).
- En iPhone, la app tiene que estar en la pantalla de inicio.
- Durante el paralelo un móvil dado de alta en la v2 recibirá los avisos de las dos versiones. Al pasar a
  producción esa alta de `/v2/` caduca sola.
- La primera alta solo se puede hacer cuando el paralelo ya se haya ejecutado una vez.

## Paso 0 · Preparativos
1. Revisar y fusionar el PR. Al fusionarlo no se ejecuta nada por sí solo.
2. Los secretos que hacen falta ya existen para la v1: `PWA_KEY` (y `PWA_KEY_NEW` si cambias de clave),
   `VAPID_JWK`, `REVX_API_KEY`, `REVX_PRIVATE_KEY`, `DRIVE_BRIDGE_URL`, `DRIVE_BRIDGE_KEY`. El ensayo usa solo la
   clave; el paralelo, además `VAPID_JWK`.
3. Comprobar que la clave es larga: el estado cifrado es público y se puede atacar sin límite de intentos.

## Paso 1 · Ensayo de migración (no escribe nada)
Necesita el paso 0 hecho: el código de la v2 tiene que estar en `main`.

1. Actions → «v2 ensayo de migración» → *Run workflow*, con la rama `main`.
2. Debe terminar con «ensayo correcto». Si falla, parar aquí.

Comprueba que tu clave descifra el estado real, que encaja en el formato nuevo y que no se pierden movimientos,
activos de Revolut X, vigilancia, posiciones manuales, tickers ni dispositivos con avisos. **No** comprueba que
los importes y las posiciones calculadas coincidan: eso se mira en la app durante el paso 2.

## Paso 2 · Una semana en paralelo
1. Settings → Pages → *Source*: **GitHub Actions**.
2. Copiar `workflows/v2-paralelo.yml` a `.github/workflows/`.
3. Lanzarlo una vez a mano. Después se ejecuta solo tras cada pasada de la v1.
4. Quedan publicadas:
   - `https://kateston23.github.io/centinela-app/` → v1, igual que ahora.
   - `https://kateston23.github.io/centinela-app/v2/` → v2, con la misma clave.
5. La primera vez guarda el estado de la v1 en la rama `backup/v1-estado-previo`, que no se vuelve a tocar.
6. Durante la semana, comparar en la app: posiciones, valor total, valores sin precio y resultado realizado.
   Si el workflow escribe un «aviso», la v2 conserva un extracto de Drive distinto del de la v1.

La v2 guarda su estado cifrado y el seguimiento de señales en la rama `v2-estado` (un solo commit).

## Paso 3 · Sustituir la v1 (requiere otro sí)
1. Guardar una copia final: `uv run centinela deploy backup --branch backup/v1-estado-final --file data.enc.json`.
2. Actions → «Centinela» → *Disable workflow*. No borrar `engine/` ni `web/` todavía.
3. Quitar `v2-paralelo.yml` y copiar `v2-produccion.yml`.
4. En `main`: `v2-lab.yml` y `v2-ci.yml` apuntan a la rama de trabajo; cambiar `branches` a `[main]`.
   Sin esto, los resultados del laboratorio se quedan congelados.
5. Quitar `tests/unit/test_v1_untouched.py`, que deja de tener sentido.
6. Borrar `engine/`, `web/` y `regime.yml` solo después de un mes sin problemas, y antes mover el cálculo
   del régimen cripto (la v2 aún lo lanza).

## Vuelta atrás

**Durante el paralelo:** desactivar «v2 en paralelo» y volver Settings → Pages → *Source* a la rama `gh-pages`.
La v1 no se ha modificado. (Si se deja el origen en «GitHub Actions» y se desactiva el workflow, la web se congela.)

**Después de sustituirla:**
1. Desactivar «v2 producción».
2. Reactivar «Centinela» y poner Pages otra vez en la rama `gh-pages`.
3. Lanzar «Centinela» a mano. La v2 nunca escribe en `gh-pages`, así que el estado de la v1 sigue como quedó;
   los extractos nuevos de Drive los vuelve a leer ella sola.
4. En el móvil puede hacer falta recargar dos veces para que vuelva la app anterior.
5. Si `gh-pages` se hubiera estropeado, `data.enc.json` está en `backup/v1-estado-final`.

## Rutina de noticias
Hoy lee `…/centinela-app/ai-request.json` y escribe `ai/notes.json` en `main`. La v2 lee ese mismo fichero,
así que **durante el paralelo no hay que tocar la rutina**.

Al sustituir la v1, la petición la genera `centinela deploy news-request` con la misma dirección, pero:

- Contiene solo `at`, `symbols[] {symbol, kind, price, currency}` (candidatas del escáner) y `cryptoRegime`.
- Ya no incluye `prevThesis`, `news`, `marketNews`, `fundamentals` ni los indicadores de cada símbolo.
- **No incluye tus posiciones**: el fichero es público y hoy las revela. La contrapartida es que la rutina
  solo analizará un valor tuyo si además sale en el escáner.

Habrá que ajustar las instrucciones de la rutina a ese formato; no la he modificado.

## Qué está probado y qué no
- Probado en local con datos inventados: ramas de datos, copia previa, composición del estado, rotación de
  clave, montaje del sitio, dos pasadas seguidas del paralelo y las dos apps servidas juntas en Chromium.
- No probado: los workflows en GitHub Actions, el despliegue en Pages y nada con tu estado real.
- La v1 borra las cachés ajenas al actualizarse, así que durante el paralelo la v2 puede perder el modo sin
  conexión hasta que se vuelva a abrir con red.

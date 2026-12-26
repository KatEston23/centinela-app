# Fase 9 · Cambio a producción (con la parte privada en el repositorio privado)

**Nada está activado.** Lo único instalado en el repositorio público es el ensayo de migración (manual, no escribe nada).

## Reparto

| Repositorio | Qué hace |
|---|---|
| `centinela` (privado) | Drive, Revolut X, cálculo de cartera, seguimiento con tus compras, avisos, secretos y registros |
| `centinela-app` (público) | Código, laboratorio con datos de mercado y la app con el estado cifrado |

El privado ejecuta el código de un **commit fijado** del público y deja en la rama `v2-datos` del público solo
`data.enc.json` (cifrado), `market.json`, `tracking.json`, `signals.json` y `ai-request.json`. Si hay un fichero
de más, un campo privado, un símbolo fuera del universo público o un estado sin cifrar, no publica nada.

El ensayo de `centinela-app` se ejecutó una vez y en su registro solo salió «ensayo correcto». Ya no hace falta:
conviene borrar `.github/workflows/v2-ensayo.yml` de `main` para que el repositorio público no vuelva a usar tu clave.

## La web: GitHub Pages, decidido por el usuario el 26 de diciembre

El privado compila la app, le añade los datos ya comprobados y la deja en la rama `v2-web`. Pages solo tiene que
servir esa rama. En `centinela-app` no se ejecuta nada privado.

Settings → Pages → *Source*: **Deploy from a branch** → rama **`v2-web`**, carpeta `/ (root)`. La rama no existe
hasta la primera ejecución correcta del privado. La dirección es la de siempre,
`https://kateston23.github.io/centinela-app/`, y es pública: los datos van cifrados y su única protección es la
longitud de la clave. La web muestra solo la v2; la v1 sigue calculando y avisando, pero sin web, como hasta ahora.

**Avisos:** dije que los móviles de la v1 seguirían recibiendo avisos sin hacer nada. Eso solo vale si la app vuelve
a servirse **en la misma dirección**. Con cualquier otra, hay que darlos de alta de nuevo. No sé si la app instalada
sigue recibiendo con Pages apagada.

## Secretos que tienes que tener en `centinela` (Settings → Secrets and variables → Actions)

No he podido ver cuáles existen ya. GitHub nunca enseña el valor de un secreto: hace falta el original.

| Secreto | De dónde sale |
|---|---|
| `PWA_KEY` | Tu clave actual (la que usa la v1). `PWA_KEY_NEW` solo si la estás cambiando |
| `VAPID_JWK` | El JSON original. Si no lo tienes, habrá que generar otro y **todos los móviles se dan de alta de nuevo** |
| `REVX_API_KEY`, `REVX_PRIVATE_KEY` | Puedes crear una clave nueva en Revolut X, **solo de lectura** |
| `DRIVE_BRIDGE_URL`, `DRIVE_BRIDGE_KEY` | Tu script de Apps Script |
| `APP_TOKEN` | Token de acceso *fine-grained* de GitHub: solo `centinela-app`, solo *Contents: Read and write*. Caduca (máximo un año): al renovarlo, se cambia aquí |

El token puede escribir en **cualquier rama** de `centinela-app`; el código solo escribe en `v2-datos` y `v2-web`,
pero conviene proteger `main`. No protejas `gh-pages`: la v1 la reescribe.

Variable (no secreto) `SUSTITUYE_V1`: déjala sin crear hasta el paso 6.

## Pasos (todos tuyos o con tu sí)
1. Crear los secretos.
2. Fusionar en `centinela-app` el código de este cambio y poner en la plantilla del privado el commit resultante
   de `main` en lugar del actual. Vale usar el commit de la rama mientras no se borre.
3. En `centinela`: copiar `v2/plantillas/v2-privado.yml` a `.github/workflows/` en `main` (los horarios solo
   funcionan desde la rama principal). El workflow «Centinela» del privado sigue desactivado.
4. Lanzarlo a mano una vez, revisar el registro y **anotar cuánto ha tardado**.
5. Encender Pages con la rama `v2-web` (ver arriba) y comparar la v2 con Revolut durante una semana.
6. Solo cuando la v2 te convenza: desactivar «Centinela» en `centinela-app` y crear
   `SUSTITUYE_V1` = `true`.

Mientras la v1 siga viva, cada pasada parte de su estado y la v2 solo avisa a los móviles dados de alta en ella.

## Vuelta atrás
- **Antes del paso 6:** desactivar «v2 privado». La v1 no se ha tocado. La v2 solo escribe en `v2-estado`
  (privado), `v2-datos` y `v2-web` (público); se pueden borrar.
- **Después del paso 6:** quitar `SUSTITUYE_V1`, reactivar «Centinela» en `centinela-app` y lanzarlo. La v2 nunca
  escribe en `gh-pages`, así que el estado de la v1 está como quedó.

## Minutos
GitHub Free incluye 2000 minutos al mes para repositorios privados, compartidos entre todos los tuyos, y redondea
cada job al minuto siguiente. No sé qué plan tienes.

- 12 pasadas al día × 30 = **360 al mes**.
- Medido el 26 de diciembre: 3 min 25 s con Revolut X (más de 2 min son suyos) → 1440 al mes. Con la v1 viva no se
  lee Revolut X: unos 80 s → **unos 720 al mes**. Antes de sustituir la v1 conviene acelerar esa lectura.
  La referencia es la descarga de 47 símbolos en Actions, dentro de un paso que tardó 78 s en total.
- La app se compila solo cuando cambia el commit; después sale de la caché.
- Tope: cada pasada se corta a los 5 minutos → como mucho 1800.
- Cada alta de avisos o lanzamiento a mano suma.

Comprueba la cifra real tras el paso 4 y en Settings → Billing.

## Avisos
Como mucho 3 por pasada, sin importes, cifrados de extremo a extremo. Con pasadas cada 2 horas llegan más tarde que
los de la v1. Alta de un móvil: en la app, Hoy → «Avisos en el móvil» → copiar el código → en `centinela`,
Actions → «v2 privado» → *Run workflow* y pegarlo.

## Lo que la v2 no hace y la v1 sí
Estadísticas de euforia y pánico, vigilar o quitar valores desde el móvil, avisos de salidas a bolsa, alto riesgo y
grandes subidas, titulares cada hora y métricas de valoración, Excel diario en Drive y disponibilidad en Revolut.
Las decisiones que tomes en la app se quedan en el dispositivo.

## Rutina de noticias
La v1 sigue publicando su petición. La de la v2 queda en `v2-datos` y solo lleva candidatas del escáner, no tus
posiciones. Al retirar la v1 habrá que apuntar la rutina a ese fichero; no la he modificado.

## Qué está probado y qué no
- En local, con datos inventados y sin red: los pasos de la plantilla (dos pasadas contra repositorios de mentira),
  la guarda de publicación y la salida de todas las órdenes con datos privados, también al fallar.
- **No probado:** la plantilla en GitHub Actions, el token de publicación, los secretos, Revolut X, el puente de
  Drive, tu estado real con `build-state`, ningún móvil real y el consumo de minutos.

## Qué incluye
- Paquete `centinela/`: datos, laboratorio F0-F7, riesgo, escáner, seguimiento, cartera (extractos, Drive y Revolut X en solo lectura) y estado cifrado.
- App en `app/`: cinco pantallas, demostración, sin conexión y avisos al móvil.
- Manual y plantillas del cambio a producción en `docs-v2/fase9/`.
- Un workflow nuevo activo: `v2-ensayo.yml`.

## Qué pasa al fusionarlo
Nada se ejecuta ni se publica por sí solo. La v1 no cambia (`engine/`, `web/`, `ai/`, `centinela.yml`, `regime.yml`).

- `v2-ensayo.yml` solo se lanza a mano: descifra el estado real en memoria, comprueba la migración y no escribe nada.
- `v2-ci.yml` se ejecuta en los PR, sin secretos. `v2-lab.yml` solo reacciona a la rama de trabajo.
- Las demás plantillas quedan fuera de `.github/workflows/`.

## Comprobado
- CI: ruff, mypy estricto, pytest, Vitest y Playwright.
- Laboratorio con datos reales (47 símbolos, 2016-2026): 6 recetas, **ninguna sobrevive** (`lab/results/run-summary.md`).

## Sin comprobar
Nada se ha probado con el estado ni los extractos reales, ni en un móvil real, ni contra el puente de Drive o la CLI de Revolut X desde Actions. El ensayo no se ha ejecutado nunca en GitHub.

## Antes de retirar la v1
Faltan funciones de la v1: ver la tabla de `docs-v2/fase9/README.md`.

## Al fusionar
Conviene **Squash and merge** y revisar el mensaje: varios commits de la rama llevan en `Co-Authored-By` el nombre de un modelo de IA, contra lo pedido.

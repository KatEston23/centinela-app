# Centinela

Laboratorio de trading personal en español: busca oportunidades, prueba estrategias y sigue sus señales sobre la **cartera real** del usuario, que es quien opera a mano. No hay cuenta ficticia.
El plan de la v2 está en `PLAN.md`. Léelo entero antes de tocar código.

## Reglas que no se rompen
1. **La IA propone, el código juzga.** Ningún LLM decide si una estrategia pasa, ni cambia umbrales de `config/gates.toml`.
2. **Nunca se envían órdenes reales.** No hay código que compre o venda. Revolut X es de solo lectura.
3. **El repositorio es público.** Nada personal sin cifrar: ni cartera, ni importes, ni correo, ni claves, ni logs con ellos. `trader/` y `out/` no se suben.
4. **Sin mirar al futuro.** Señal al cierre de la vela `i`, ejecución en la apertura de `i+1`.
5. **Todo experimento se registra**, también los que fallan. El registro solo crece.
6. **No se debilita un test ni un umbral para que algo pase.** Si una estrategia muere, muere. Cero supervivientes es un resultado válido.
7. **La v1 sigue en producción** (`engine/`, `web/*.html|js|css`, `ai/`, `.github/workflows/centinela.yml|regime.yml`, ramas `main` y `gh-pages`). No se modifica hasta la fase 9, que requiere el sí del usuario.
   Esto limita el desarrollo de la v2, no el funcionamiento de la v1: sus workflows y la rutina de noticias siguen escribiendo en `main` (`ai/notes.json`) como siempre.

## Convenciones
- Python 3.12, tipado estricto; TypeScript en `app/`. Textos de interfaz en español; identificadores en inglés.
- Dinero y precios siempre con divisa. Fechas en UTC; se convierten solo al mostrar.
- Skills de terceros en `.claude/skills/` (MIT/Apache): no se editan. `trader-*` escriben en `trader/`, que está ignorado.

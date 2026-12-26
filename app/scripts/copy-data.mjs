// Copia los resultados públicos del laboratorio dentro de la app. Si faltan, la app muestra «sin datos».
import { copyFileSync, existsSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const app = join(dirname(fileURLToPath(import.meta.url)), "..");
const results = join(app, "..", "lab", "results");
const target = join(app, "public", "data");
rmSync(target, { recursive: true, force: true });
mkdirSync(target, { recursive: true });
for (const [from, to] of [["latest.json", "lab.json"], ["market.json", "market.json"], ["tracking.json", "tracking.json"]]) {
  if (existsSync(join(results, from))) copyFileSync(join(results, from), join(target, to));
}

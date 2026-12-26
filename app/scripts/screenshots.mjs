// Capturas de la app. Necesita `npm run build` y `npm run preview` en marcha.
//   node scripts/screenshots.mjs [carpeta] [escala]
import { existsSync, mkdirSync } from "node:fs";
import { chromium } from "@playwright/test";

const out = process.argv[2] ?? "../docs-v2/screenshots";
const scale = Number(process.argv[3] ?? 2);
const base = "http://localhost:4173/centinela-app/";
mkdirSync(out, { recursive: true });
const preinstalled = "/opt/pw-browsers/chromium";
const browser = await chromium.launch(existsSync(preinstalled) ? { executablePath: preinstalled } : {});

async function session(name, { width, height, scheme, entry }) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale, colorScheme: scheme, locale: "es-ES", serviceWorkers: "block" });
  const page = await context.newPage();
  await page.goto(base);
  const shot = async (file) => {
    await page.waitForTimeout(350);
    // Ventana tan alta como el contenido: la barra inferior queda en su sitio y no tapa nada
    const full = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.setViewportSize({ width, height: Math.max(height, full) });
    await page.waitForTimeout(150);
    await page.screenshot({ path: `${out}/${name}-${file}.png` });
    await page.setViewportSize({ width, height });
  };
  if (name === "movil") await shot("00-desbloqueo");
  await page.getByRole("button", { name: entry }).click();
  await page.getByRole("heading", { name: "Hoy", level: 1 }).waitFor();
  return { context, page, shot };
}

async function visit(page, hash) {
  await page.evaluate((h) => { location.hash = h; }, hash);
  await page.locator(".skeleton").first().waitFor({ state: "detached" }).catch(() => {});
}

const phone = { width: 390, height: 844, scheme: "light", entry: "Ver demostración" };
const demo = await session("movil", phone);
for (const [file, hash] of [["01-hoy", "/hoy"], ["02-mercado", "/mercado"], ["04-cartera", "/cartera"], ["05-laboratorio", "/laboratorio"], ["07-seguimiento", "/seguimiento"]]) {
  await visit(demo.page, hash);
  await demo.shot(file);
}
await visit(demo.page, "/mercado");
await demo.page.locator(".cards a").first().click();
await demo.shot("03-mercado-detalle");
await visit(demo.page, "/laboratorio/donchian_20");
await demo.shot("06-laboratorio-detalle");
await visit(demo.page, "/seguimiento");
await demo.page.locator("section", { hasText: "Cerradas" }).locator("a.row").first().click();
await demo.shot("08-seguimiento-revision");
await demo.context.close();

const real = await session("real", { ...phone, scheme: "dark", entry: "Solo datos públicos" });
for (const [file, hash] of [["01-hoy", "/hoy"], ["02-mercado", "/mercado"], ["03-mercado-detalle", "/mercado/AMZN"], ["05-laboratorio", "/laboratorio"], ["07-seguimiento", "/seguimiento"]]) {
  await visit(real.page, hash);
  await real.shot(file);
}
await real.context.close();

const wide = await session("escritorio", { width: 1280, height: 800, scheme: "light", entry: "Ver demostración" });
for (const [file, hash] of [["02-mercado", "/mercado"], ["06-laboratorio-detalle", "/laboratorio/trend_cross"]]) {
  await visit(wide.page, hash);
  await wide.shot(file);
}
await wide.context.close();
await browser.close();

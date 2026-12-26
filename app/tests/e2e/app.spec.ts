import { expect } from "@playwright/test";
import { go, KEY, noSeriousA11y, noSideScroll, openDemo, servePrivate, TABS, test } from "./helpers";

test("desbloqueo con clave errónea y correcta", async ({ page }) => {
  await servePrivate(page);
  await page.goto("./");
  await noSeriousA11y(page);
  await page.getByLabel("Clave").fill("mala");
  await page.getByRole("button", { name: "Desbloquear" }).click();
  await expect(page.getByRole("alert")).toContainText("Clave incorrecta");
  await page.getByLabel("Clave").fill(KEY);
  await page.getByRole("button", { name: "Desbloquear" }).click();
  await expect(page.getByRole("heading", { name: "Hoy", level: 1 })).toBeVisible();
  await go(page, "cartera");
  await expect(page.getByText("INITECH").first()).toBeVisible();
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain("INITECH");
});

test("la cartera enseña la fecha del extracto y lo ya realizado", async ({ page }) => {
  await openDemo(page);
  await go(page, "cartera");
  await expect(page.getByText(/Último extracto: 20 dic 2026/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Resultado ya realizado" })).toBeVisible();
});

test("un extracto de hace más de 14 días avisa", async ({ page }) => {
  await servePrivate(page);
  await page.clock.setFixedTime(new Date("2027-01-15T12:00:00Z"));
  await page.goto("./");
  await page.getByLabel("Clave").fill(KEY);
  await page.getByRole("button", { name: "Desbloquear" }).click();
  await go(page, "cartera");
  await expect(page.getByText(/tiene más de 14 días/)).toBeVisible();
});

test("sin datos privados publicados lo dice", async ({ page, watch }) => {
  watch.allow.push(/404/);
  await page.route("**/data.enc.json", (route) => route.fulfill({ status: 404, body: "no" }));
  await page.goto("./");
  await page.getByLabel("Clave").fill(KEY);
  await page.getByRole("button", { name: "Desbloquear" }).click();
  await expect(page.getByRole("alert")).toContainText("Todavía no hay datos privados");
});

test("las cinco pantallas, en claro y oscuro", async ({ page }) => {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await openDemo(page);
    for (const tab of TABS) {
      await go(page, tab);
      await noSideScroll(page);
      await noSeriousA11y(page);
    }
    await page.getByRole("button", { name: "Cerrar y bloquear" }).click();
  }
});

test("los detalles se abren sin desplazamiento horizontal", async ({ page }) => {
  await openDemo(page);
  for (const [tab, link] of [["mercado", ".cards a"], ["laboratorio", ".cards a"], ["seguimiento", "a.row"]] as const) {
    await go(page, tab);
    await page.locator(link).first().click();
    await expect(page.locator(".back")).toBeVisible();
    await expect(page.locator(".chart canvas").first()).toBeVisible();
    await noSideScroll(page);
    await noSeriousA11y(page);
  }
});

test("una decisión pendiente se responde y se recuerda", async ({ page }) => {
  await openDemo(page);
  const card = page.locator("section", { has: page.getByRole("heading", { name: "Espera tu decisión" }) });
  const items = card.locator(".decision");
  await expect(card.getByRole("button", { name: "Aprobar" })).toBeVisible();
  const before = await items.count();
  expect(before).toBeGreaterThan(1);
  await card.getByRole("button", { name: "Aprobar" }).click();
  await expect(items).toHaveCount(before - 1);
  await card.getByRole("button", { name: "Ninguna" }).first().click();
  await expect(items).toHaveCount(before - 2);
  await page.reload();
  await openDemo(page);
  await expect(items).toHaveCount(before - 2);
});

test("revisión de una señal", async ({ page }) => {
  await openDemo(page);
  await go(page, "seguimiento");
  await page.locator("section", { hasText: "Cerradas" }).locator("a.row").first().click();
  const yes = page.getByRole("button", { name: "Cumple las reglas" });
  await yes.click();
  await expect(yes).toHaveAttribute("aria-pressed", "true");
  await page.locator(".back").click();
  await expect(page.getByText("Cumple", { exact: true })).toBeVisible();
});

test("estados vacíos con solo datos públicos", async ({ page }) => {
  await page.route("**/data/tracking.json", (route) =>
    route.fulfill({ json: { since: "2026-12-24", strategies: [], open: [], closed: [], pending: [], checks: {}, charts: {} } }));
  await page.goto("./");
  await page.getByRole("button", { name: "Solo datos públicos" }).click();
  await expect(page.getByText("Nada espera tu decisión")).toBeVisible();
  await go(page, "cartera");
  await expect(page.getByText("La cartera está cifrada")).toBeVisible();
  await go(page, "seguimiento");
  await expect(page.getByText("No hay señales en seguimiento")).toBeVisible();
});

test("error y ausencia de datos", async ({ page, watch }) => {
  watch.allow.push(/500|404|Failed to load resource/);
  let broken = true;
  await page.route("**/data/market.json", (route) => (broken ? route.fulfill({ status: 500, body: "x" }) : route.fallback()));
  await page.route("**/data/lab.json", (route) => route.fulfill({ status: 404, body: "x" }));
  await page.goto("./#/mercado");
  await page.getByRole("button", { name: "Solo datos públicos" }).click();
  await expect(page.getByRole("alert")).toContainText("No se pudo cargar");
  broken = false;
  await page.getByRole("button", { name: "Reintentar" }).click();
  await expect(page.getByRole("heading", { name: "Mercado", level: 1 })).toBeVisible();
  await go(page, "hoy");
  await page.getByRole("navigation").getByRole("link", { name: "Laboratorio" }).click();
  await expect(page.getByText("Sin datos todavía")).toBeVisible();
});

test("datos antiguos avisan", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2028-03-01T12:00:00Z"));
  await page.goto("./");
  await page.getByRole("button", { name: "Solo datos públicos" }).click();
  await expect(page.getByText(/Datos antiguos/)).toBeVisible();
});

test.describe("sin conexión", () => {
  test.use({ serviceWorkers: "allow" });
  test("abre con lo guardado", async ({ page, context }) => {
    await openDemo(page);
    await page.evaluate(() => navigator.serviceWorker.ready.then(() => undefined));
    await context.setOffline(true);
    await page.reload();
    await openDemo(page);
    await expect(page.getByText(/Sin conexión/)).toBeVisible();
    await go(page, "laboratorio");
    await expect(page.getByRole("heading", { name: "Embudo" })).toBeVisible();
  });
});

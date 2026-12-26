import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type Page } from "@playwright/test";

export const KEY = "DEMO-CLAVE-1234";
export const TABS = ["hoy", "mercado", "cartera", "laboratorio", "seguimiento"] as const;
const envelope = readFileSync(new URL("../fixtures/data.enc.json", import.meta.url), "utf8");

/** Cada prueba falla si hay errores en consola o peticiones fuera del propio servidor. */
export const test = base.extend<{ watch: { errors: string[]; external: string[]; allow: RegExp[] } }>({
  watch: [
    async ({ page }, use) => {
      const watch = { errors: [] as string[], external: [] as string[], allow: [] as RegExp[] };
      page.on("console", (m) => m.type() === "error" && watch.errors.push(m.text()));
      page.on("pageerror", (e) => watch.errors.push(e.message));
      page.on("request", (r) => {
        const url = new URL(r.url());
        if (url.protocol.startsWith("http") && url.host !== "localhost:4173") watch.external.push(r.url());
      });
      await use(watch);
      expect(watch.errors.filter((e) => !watch.allow.some((a) => a.test(e)))).toEqual([]);
      expect(watch.external).toEqual([]);
    },
    { auto: true },
  ],
});

export const servePrivate = (page: Page) =>
  page.route("**/centinela-app/data.enc.json", (route) => route.fulfill({ contentType: "application/json", body: envelope }));

export async function openDemo(page: Page) {
  await page.goto("./");
  await page.getByRole("button", { name: "Ver demostración" }).click();
  await expect(page.getByRole("heading", { name: "Hoy", level: 1 })).toBeVisible();
}

export async function go(page: Page, tab: string) {
  await page.getByRole("navigation", { name: "Secciones" }).getByRole("link", { name: new RegExp(`^${tab}$`, "i") }).click();
  await expect(page.getByRole("heading", { level: 1, name: new RegExp(`^${tab}$`, "i") })).toBeVisible();
}

export async function noSideScroll(page: Page) {
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(extra).toBeLessThanOrEqual(0);
}

export async function noSeriousA11y(page: Page) {
  const result = await new AxeBuilder({ page }).analyze();
  const serious = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}

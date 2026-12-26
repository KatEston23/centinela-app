import { expect } from "@playwright/test";
import { decrypt, type Envelope } from "../../src/lib/crypto";
import { go, KEY, noSeriousA11y, noSideScroll, openDemo, servePrivate, test } from "./helpers";

const ENDPOINT = "https://push.example.com/send/e2e";

// El navegador de pruebas no tiene servicio de avisos: se sustituye la suscripción
const fakePush = () => {
  let active: unknown = null;
  const subscription = {
    endpoint: "https://push.example.com/send/e2e",
    toJSON: () => ({ endpoint: "https://push.example.com/send/e2e", keys: { p256dh: "BPub", auth: "secreto" } }),
    unsubscribe: async () => ((active = null), true),
  };
  Object.defineProperty(Notification, "permission", { get: () => "default", configurable: true });
  Notification.requestPermission = async () => "granted";
  PushManager.prototype.getSubscription = async () => active as PushSubscription | null;
  PushManager.prototype.subscribe = async () => ((active = subscription), active as PushSubscription);
};

test.describe("avisos", () => {
  test.use({ serviceWorkers: "allow" });

  test("activar genera un código cifrado y no contacta con nadie", async ({ page }) => {
    await page.addInitScript(fakePush);
    await servePrivate(page);
    await page.goto("./");
    await page.getByLabel("Clave").fill(KEY);
    await page.getByRole("button", { name: "Desbloquear" }).click();
    await page.getByRole("button", { name: "Activar avisos en este dispositivo" }).click();
    const code = await page.getByLabel("Código de alta").inputValue();
    expect(code).not.toContain(ENDPOINT);
    const inside = (await decrypt(JSON.parse(code) as Envelope, KEY)) as { op: string; sub: { endpoint: string } };
    expect(inside).toMatchObject({ op: "push-sub", sub: { endpoint: ENDPOINT } });
    await noSideScroll(page);
    await noSeriousA11y(page);
    await page.getByRole("button", { name: "Desactivar aquí" }).click();
    await expect(page.getByRole("button", { name: "Activar avisos en este dispositivo" })).toBeVisible();
  });
});

test("la demostración no ofrece activar avisos", async ({ page }) => {
  await openDemo(page);
  await go(page, "hoy");
  await expect(page.getByRole("heading", { name: "Avisos en el móvil" })).toHaveCount(0);
});

import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { describe, expect, it } from "vitest";

type Listener = (event: Record<string, unknown>) => void;

function load() {
  const source = readFileSync(new URL("../../public/sw.js", import.meta.url), "utf8")
    .replace("__VERSION__", "test").replace("__PRECACHE__", "[]");
  const listeners: Record<string, Listener> = {};
  const shown: { title: string; options: Record<string, unknown> }[] = [];
  const opened: string[] = [];
  const scope = "https://example.com/centinela-app/";
  const self = {
    addEventListener: (name: string, fn: Listener) => (listeners[name] = fn),
    location: new URL(scope),
    registration: { scope, showNotification: async (title: string, options: Record<string, unknown>) => void shown.push({ title, options }) },
    clients: { matchAll: async () => [], openWindow: async (url: string) => void opened.push(url), claim: async () => {} },
    skipWaiting: async () => {},
  };
  runInNewContext(source, { self, caches: {}, fetch: async () => new Response(), URL, Response });
  const fire = async (name: string, event: Record<string, unknown>) => {
    let waited: Promise<unknown> = Promise.resolve();
    listeners[name]?.({ ...event, waitUntil: (p: Promise<unknown>) => (waited = p) });
    await waited;
  };
  return { fire, shown, opened };
}

describe("avisos en el service worker", () => {
  it("muestra el aviso que envía el motor (v1 o v2)", async () => {
    const sw = load();
    await sw.fire("push", { data: { json: () => ({ title: "AAA cae un 9 %", body: "x", tag: "move:AAA", url: "./#/cartera" }) } });
    expect(sw.shown[0]?.title).toBe("AAA cae un 9 %");
    expect(sw.shown[0]?.options).toMatchObject({ body: "x", tag: "move:AAA", data: { url: "./#/cartera" } });
  });

  it("un aviso mal formado no se pierde", async () => {
    const sw = load();
    await sw.fire("push", { data: { json: () => { throw new Error("no es json"); }, text: () => "texto suelto" } });
    await sw.fire("push", {});
    expect(sw.shown.map((n) => [n.title, n.options.body])).toEqual([["Centinela", "texto suelto"], ["Centinela", ""]]);
  });

  it("al tocarlo abre la app y nunca otra web", async () => {
    const sw = load();
    const click = (url: string) => sw.fire("notificationclick", { notification: { close: () => {}, data: { url } } });
    await click("./#/cartera");
    await click("https://otra-web.example.net/x");
    expect(sw.opened).toEqual(["https://example.com/centinela-app/#/cartera", "https://example.com/centinela-app/"]);
  });
});

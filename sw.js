// Sin conexión: la app desde caché; los datos, de la red y, si falla, la última copia.
const CACHE = "centinela-v2-ba2f75165a46";
const PRECACHE = ["./","assets/index-C7lvt0IR.css","assets/index-HGh7bxmn.js","data/lab.json","data/market.json","data/tracking.json","demo/market.json","demo/state.json","demo/tracking.json","icons/apple-touch-icon.png","icons/icon-192.png","icons/icon-512.png","icons/icon-maskable-512.png","index.html","manifest.webmanifest"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("centinela-v2-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

// Avisos: el motor los envía cifrados (Web Push); sirve el mismo formato que usaba la v1
self.addEventListener("push", (event) => {
  let message = {};
  try {
    message = event.data ? event.data.json() : {};
  } catch {
    message = { body: event.data.text() };
  }
  event.waitUntil(self.registration.showNotification(message.title || "Centinela", {
    body: message.body || "", icon: "icons/icon-192.png", badge: "icons/icon-192.png",
    tag: message.tag || "centinela", renotify: true, data: { url: message.url || "./" },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const scope = self.registration.scope;
  let url = new URL(event.notification.data?.url || "./", scope).href;
  if (!url.startsWith(scope)) url = scope; // nunca se abre otra web
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
    const open = windows.find((w) => w.url.startsWith(scope));
    if (!open) return self.clients.openWindow(url);
    open.navigate(url).catch(() => {});
    return open.focus();
  }));
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  const isData = url.pathname.endsWith(".json");
  event.respondWith(isData ? networkFirst(event.request) : cacheFirst(event.request));
});

async function networkFirst(request) {
  const cache = await caches.open(CACHE);
  try {
    const response = await fetch(request, { cache: "no-store" });
    if (response.ok) await cache.put(request, response.clone());
    return response;
  } catch (error) {
    const saved = await cache.match(request, { ignoreSearch: true, ignoreVary: true });
    if (saved) return saved;
    throw error;
  }
}

async function cacheFirst(request) {
  const saved = await caches.match(request, { ignoreSearch: true, ignoreVary: true });
  if (saved) return saved;
  if (request.mode === "navigate") {
    const shell = await caches.match("./", { ignoreVary: true });
    if (shell) return shell;
  }
  // Si falta (la v1 borra cachés ajenas al activarse), se trae y se vuelve a guardar
  const response = await fetch(request);
  if (response.ok) {
    const cache = await caches.open(CACHE);
    await cache.put(request, response.clone());
  }
  return response;
}

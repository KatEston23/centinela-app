// Alta de avisos sin servicios de terceros: la suscripción sale cifrada en un código que el usuario pega.
import type { PrivateState } from "./types";

export const pushSupported = (): boolean => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** En iPhone solo funcionan con la app abierta desde la pantalla de inicio. */
export function needsInstall(): boolean {
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  return ios && !matchMedia("(display-mode: standalone)").matches && (navigator as { standalone?: boolean }).standalone !== true;
}

export const serverKey = (state: PrivateState): string | null => state.push?.key ?? state.v1_extra?.push?.key ?? null;

export const knownEndpoints = (state: PrivateState): string[] =>
  [...(state.push?.subs ?? []), ...(state.v1_extra?.push?.subs ?? [])].map((s) => s.endpoint);

export function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = base64url.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(base64url.length / 4) * 4, "=");
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
}

export function deviceName(): string {
  const found = /iPhone|iPad|Android|Mac|Windows/.exec(navigator.userAgent);
  return found?.[0] ?? "Navegador";
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const registration = await navigator.serviceWorker.getRegistration();
  return (await registration?.pushManager.getSubscription()) ?? null;
}

export async function subscribe(key: string): Promise<PushSubscription> {
  // iOS exige pedir el permiso en el mismo toque
  if ((await Notification.requestPermission()) !== "granted") {
    throw new Error("No diste permiso. Puedes cambiarlo en los ajustes de notificaciones del móvil.");
  }
  const registration = await navigator.serviceWorker.ready;
  return (
    (await registration.pushManager.getSubscription()) ??
    registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) })
  );
}

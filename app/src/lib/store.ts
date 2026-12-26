// Carga de documentos y decisiones. Las decisiones se guardan solo en este dispositivo.
import { decrypt, encrypt, type Envelope } from "./crypto";
import { NO_DECISIONS, type Decisions } from "./logic";
import type { Lab, Market, PrivateState, Tracking } from "./types";

export type Mode = "private" | "demo" | "public";

export type Doc<T> =
  | { status: "loading" }
  | { status: "ok"; data: T }
  | { status: "missing" }
  | { status: "error"; message: string };

export class NoPrivateDataError extends Error {
  constructor() {
    super("Todavía no hay datos privados publicados. Puedes ver la demostración o los datos públicos.");
  }
}

const url = (path: string): string => `${import.meta.env.BASE_URL}${path}`;

export async function loadDoc<T>(path: string, required: (keyof T & string)[]): Promise<Doc<T>> {
  try {
    const response = await fetch(url(path), { cache: "no-store" });
    if (response.status === 404) return { status: "missing" };
    if (!response.ok) return { status: "error", message: `El servidor respondió ${response.status}.` };
    const data = (await response.json()) as T;
    if (!data || required.some((k) => (data as Record<string, unknown>)[k] === undefined)) {
      return { status: "error", message: "El fichero de datos está incompleto." };
    }
    return { status: "ok", data };
  } catch {
    return { status: "error", message: "No se pudieron leer los datos (sin conexión o fichero dañado)." };
  }
}

export interface Documents { lab: Doc<Lab>; market: Doc<Market>; tracking: Doc<Tracking> }

export async function loadDocuments(mode: Mode): Promise<Documents> {
  const folder = mode === "demo" ? "demo" : "data";
  const [lab, market, tracking] = await Promise.all([
    loadDoc<Lab>("data/lab.json", ["funnel", "strategies"]),
    loadDoc<Market>(`${folder}/market.json`, ["candidates", "data_date"]),
    loadDoc<Tracking>(`${folder}/tracking.json`, ["open", "closed", "strategies"]),
  ]);
  return { lab, market, tracking };
}

export async function unlock(passphrase: string): Promise<PrivateState> {
  let envelope: Envelope;
  try {
    const response = await fetch(url("data.enc.json"), { cache: "no-store" });
    if (!response.ok) throw new NoPrivateDataError();
    envelope = (await response.json()) as Envelope;
  } catch (error) {
    if (error instanceof NoPrivateDataError) throw error;
    throw new Error("No se pudieron leer los datos cifrados. Comprueba la conexión.");
  }
  const state = (await decrypt(envelope, passphrase)) as PrivateState;
  if (state.v !== 2) throw new Error("Los datos publicados son de la versión anterior; aún no se han migrado.");
  return state;
}

export async function demoState(): Promise<PrivateState> {
  const doc = await loadDoc<PrivateState>("demo/state.json", ["v", "portfolio"]);
  if (doc.status !== "ok") throw new Error("No se pudo cargar la demostración.");
  return doc.data;
}

const storageKey = (mode: Mode): string => `centinela:v2:decisions:${mode}`;

/** En modo privado las decisiones se guardan cifradas con la misma clave. */
export async function loadDecisions(mode: Mode, passphrase: string): Promise<Decisions> {
  const raw = localStorage.getItem(storageKey(mode));
  if (!raw) return NO_DECISIONS;
  try {
    const value = mode === "private" ? await decrypt(JSON.parse(raw) as Envelope, passphrase) : JSON.parse(raw);
    return { ...NO_DECISIONS, ...(value as Partial<Decisions>) };
  } catch {
    return NO_DECISIONS;
  }
}

export async function saveDecisions(mode: Mode, passphrase: string, decisions: Decisions): Promise<void> {
  const value = mode === "private" ? await encrypt(decisions, passphrase) : decisions;
  localStorage.setItem(storageKey(mode), JSON.stringify(value));
}

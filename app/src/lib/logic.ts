import type { Portfolio, Tracking } from "./types";

export const STALE_BUSINESS_DAYS = 2;

/** Días hábiles (lunes a viernes) en [from, to). */
export function businessDays(from: string, to: string): number {
  const end = Date.parse(`${to}T00:00:00Z`);
  let count = 0;
  for (let t = Date.parse(`${from}T00:00:00Z`); t < end; t += 86_400_000) {
    const weekday = new Date(t).getUTCDay();
    if (weekday !== 0 && weekday !== 6) count += 1;
  }
  return count;
}

export function isStale(dataDate: string, now: Date): boolean {
  return businessDays(dataDate, now.toISOString().slice(0, 10)) > STALE_BUSINESS_DAYS;
}

/** Importe orientativo sobre la cartera real; null si no hay cartera (no se inventa un capital). */
export function sizeInEuros(fraction: number, portfolio: Portfolio | null | undefined): number | null {
  return portfolio && portfolio.total_eur > 0 && portfolio.unpriced.length === 0 ? fraction * portfolio.total_eur : null;
}

export interface Decisions {
  approvals: Record<string, "approved" | "rejected">;
  links: Record<string, string>; // clave de la compra → id de señal o "none"
  reviews: Record<string, "ok" | "fail">;
}

export const NO_DECISIONS: Decisions = { approvals: {}, links: {}, reviews: {} };

export type Pending =
  | { type: "strategy"; id: string; name: string; detail: string }
  | { type: "link"; id: string; symbol: string; bought: string; options: string[] };

/** Lo que de verdad espera una decisión: estrategias que superaron F8 y compras ambiguas. */
export function pendingDecisions(
  tracking: Tracking | null | undefined, portfolio: Portfolio | null | undefined, decisions: Decisions,
): Pending[] {
  const out: Pending[] = [];
  for (const s of tracking?.strategies ?? []) {
    if (s.f8.passed && !decisions.approvals[s.id]) out.push({ type: "strategy", id: s.id, name: s.name, detail: s.f8.detail });
  }
  for (const a of portfolio?.matches?.ambiguous ?? []) {
    if (!decisions.links[a.key]) {
      out.push({ type: "link", id: a.key, symbol: a.symbol, bought: a.key.split("|")[1] ?? "", options: a.signal_ids });
    }
  }
  return out;
}

/** Rentabilidad mensual como filas por año (12 columnas, null si no hay dato). */
export function monthlyGrid(monthly: Record<string, number>): { year: string; months: (number | null)[] }[] {
  const years = new Map<string, (number | null)[]>();
  for (const [key, value] of Object.entries(monthly)) {
    const [year = "", month = ""] = key.split("-");
    const row = years.get(year) ?? Array<number | null>(12).fill(null);
    row[Number(month) - 1] = value;
    years.set(year, row);
  }
  return [...years.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([year, months]) => ({ year, months }));
}

export const OLD_STATEMENT_DAYS = 14;

export function statementAge(date: string, now: Date): { days: number; old: boolean } {
  const days = Math.floor((Date.parse(`${now.toISOString().slice(0, 10)}T00:00:00Z`) - Date.parse(`${date}T00:00:00Z`)) / 86_400_000);
  return { days, old: days > OLD_STATEMENT_DAYS };
}

export const EXIT_REASONS: Record<string, string> = { stop: "Stop", target: "Objetivo", time: "Tiempo", end: "Fin de datos" };

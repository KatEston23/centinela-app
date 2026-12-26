import type { ComponentChildren } from "preact";
import type { Doc } from "../lib/store";

export type IconName = "today" | "market" | "wallet" | "lab" | "follow" | "theme" | "lock";

const PATHS: Record<IconName, string> = {
  today: "M4 6h16M4 6v14h16V6M8 3v6M16 3v6",
  market: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  wallet: "M3 7h18v12H3zM3 7l12-3v3M16 13h2",
  lab: "M9 3h6M10 3v6l-6 10a2 2 0 0 0 2 3h12a2 2 0 0 0 2-3l-6-10V3",
  follow: "M3 17l6-6 4 4 8-8M15 7h6v6",
  theme: "M12 3a9 9 0 1 0 0 18zM12 3a9 9 0 0 1 0 18",
  lock: "M6 11h12v10H6zM9 11V7a3 3 0 0 1 6 0v4",
};

export function Icon({ name }: { name: IconName }) {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

export function Card({ title, aside, children }: { title?: string; aside?: ComponentChildren; children: ComponentChildren }) {
  return (
    <section class="card">
      {title && (
        <div class="card-head">
          <h2>{title}</h2>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export function Empty({ title, children }: { title: string; children?: ComponentChildren }) {
  return (
    <div class="empty">
      <p class="empty-title">{title}</p>
      {children && <p class="muted">{children}</p>}
    </div>
  );
}

export function Pill({ tone, children }: { tone: "good" | "bad" | "warn" | "neutral"; children: ComponentChildren }) {
  return <span class={`pill ${tone}`}>{children}</span>;
}

export function Stat({ label, value, tone }: { label: string; value: string; tone?: "good" | "bad" | undefined }) {
  return (
    <div class="stat">
      <span class="muted">{label}</span>
      <strong class={tone}>{value}</strong>
    </div>
  );
}

export const toneOf = (value: number): "good" | "bad" | undefined => (value > 0 ? "good" : value < 0 ? "bad" : undefined);

/** Estados de carga, error y ausencia de un documento. */
export function Loaded<T>({ doc, reload, missing, children }: {
  doc: Doc<T>; reload: () => void; missing: string; children: (data: T) => ComponentChildren;
}) {
  if (doc.status === "loading") {
    return (
      <div role="status" aria-label="Cargando">
        <div class="skeleton" />
        <div class="skeleton" />
      </div>
    );
  }
  if (doc.status === "error") {
    return (
      <div class="card error" role="alert">
        <p><strong>No se pudo cargar.</strong> {doc.message}</p>
        <button onClick={reload}>Reintentar</button>
      </div>
    );
  }
  if (doc.status === "missing") return <Empty title="Sin datos todavía">{missing}</Empty>;
  return <>{children(doc.data)}</>;
}

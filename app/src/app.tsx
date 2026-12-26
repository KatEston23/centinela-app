import { useEffect, useState } from "preact/hooks";
import { Unlock } from "./screens/Unlock";
import { Today } from "./screens/Today";
import { Market } from "./screens/Market";
import { Wallet } from "./screens/Wallet";
import { LabScreen } from "./screens/Lab";
import { Following } from "./screens/Following";
import { encrypt, type Envelope } from "./lib/crypto";
import { isStale, NO_DECISIONS, type Decisions } from "./lib/logic";
import { loadDecisions, loadDocuments, saveDecisions, type Documents, type Mode } from "./lib/store";
import { day, moment } from "./lib/format";
import type { PrivateState } from "./lib/types";
import { Icon, type IconName } from "./components/ui";

export interface Context {
  mode: Mode;
  docs: Documents;
  state: PrivateState | null;
  decisions: Decisions;
  decide: (next: Decisions) => void;
  reload: () => void;
  param: string | null;
  /** Cifra con la clave de la sesión (la clave no sale de la app). */
  seal: (value: unknown) => Promise<Envelope>;
}

const TABS: { id: string; label: string; icon: IconName }[] = [
  { id: "hoy", label: "Hoy", icon: "today" },
  { id: "mercado", label: "Mercado", icon: "market" },
  { id: "cartera", label: "Cartera", icon: "wallet" },
  { id: "laboratorio", label: "Laboratorio", icon: "lab" },
  { id: "seguimiento", label: "Seguimiento", icon: "follow" },
];

const LOADING: Documents = { lab: { status: "loading" }, market: { status: "loading" }, tracking: { status: "loading" } };
const THEMES = ["auto", "light", "dark"] as const;
type Theme = (typeof THEMES)[number];
const THEME_LABEL: Record<Theme, string> = { auto: "Automático", light: "Claro", dark: "Oscuro" };

const readRoute = (): [string, string | null] => {
  const [tab = "", param] = location.hash.replace(/^#\/?/, "").split("/");
  return [TABS.some((t) => t.id === tab) ? tab : "hoy", param ? decodeURIComponent(param) : null];
};

export function App() {
  const [session, setSession] = useState<{ mode: Mode; state: PrivateState | null; key: string } | null>(null);
  const [docs, setDocs] = useState<Documents>(LOADING);
  const [decisions, setDecisions] = useState<Decisions>(NO_DECISIONS);
  const [[tab, param], setRoute] = useState(readRoute);
  const [attempt, setAttempt] = useState(0);
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem("centinela:v2:theme") as Theme | null) ?? "auto");
  const [online, setOnline] = useState(navigator.onLine);

  useEffect(() => {
    const onHash = () => {
      setRoute(readRoute());
      window.scrollTo(0, 0);
    };
    const onLine = () => setOnline(navigator.onLine);
    window.addEventListener("hashchange", onHash);
    window.addEventListener("online", onLine);
    window.addEventListener("offline", onLine);
    return () => {
      window.removeEventListener("hashchange", onHash);
      window.removeEventListener("online", onLine);
      window.removeEventListener("offline", onLine);
    };
  }, []);

  useEffect(() => {
    if (theme === "auto") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    localStorage.setItem("centinela:v2:theme", theme);
  }, [theme]);

  useEffect(() => {
    if (!session) return;
    setDocs(LOADING);
    void loadDocuments(session.mode).then(setDocs);
    void loadDecisions(session.mode, session.key).then(setDecisions);
  }, [session, attempt]);

  if (!session) return <Unlock onOpen={(mode, state, key) => setSession({ mode, state, key })} />;

  const context: Context = {
    mode: session.mode,
    docs,
    state: session.state,
    decisions,
    param,
    seal: (value) => encrypt(value, session.key),
    reload: () => setAttempt((n) => n + 1),
    decide: (next) => {
      setDecisions(next);
      void saveDecisions(session.mode, session.key, next);
    },
  };

  const market = docs.market.status === "ok" ? docs.market.data : null;
  const stale = session.mode !== "demo" && market !== null && isStale(market.data_date, new Date());
  const Screen = { hoy: Today, mercado: Market, cartera: Wallet, laboratorio: LabScreen, seguimiento: Following }[tab] ?? Today;

  return (
    <div class="shell">
      <header class="top">
        <div>
          <strong class="brand">Centinela</strong>
          <span class="muted updated">
            {market ? `Datos del ${day(market.data_date)} · actualizado ${moment(market.generated_at)}` : "Sin fecha de datos"}
          </span>
        </div>
        <div class="top-actions">
          <button class="ghost" onClick={() => setTheme(THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length]!)} aria-label={`Tema: ${THEME_LABEL[theme]}. Cambiar`}>
            <Icon name="theme" />
          </button>
          <button class="ghost" onClick={() => { setSession(null); setDocs(LOADING); setDecisions(NO_DECISIONS); }} aria-label="Cerrar y bloquear">
            <Icon name="lock" />
          </button>
        </div>
      </header>

      <nav class="tabs" aria-label="Secciones">
        {TABS.map((t) => (
          <a key={t.id} href={`#/${t.id}`} aria-current={t.id === tab ? "page" : undefined}>
            <Icon name={t.icon} />
            <span>{t.label}</span>
          </a>
        ))}
      </nav>

      <main>
        {session.mode === "demo" && <p class="banner info">Demostración: símbolos, precios y cartera inventados.</p>}
        {!online && <p class="banner warn" role="status">Sin conexión: se muestran los últimos datos guardados.</p>}
        {stale && market && <p class="banner warn" role="status">Datos antiguos: la última vela es del {day(market.data_date)}.</p>}
        <Screen {...context} />
      </main>
    </div>
  );
}

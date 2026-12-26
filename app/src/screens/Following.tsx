import { useMemo } from "preact/hooks";
import type { Context } from "../app";
import { Candles, type Level, type Marker } from "../components/Chart";
import { Card, Empty, Loaded, Pill, Stat, toneOf } from "../components/ui";
import { day, number, percent, rMultiple } from "../lib/format";
import { EXIT_REASONS } from "../lib/logic";
import type { Signal, Tracking } from "../lib/types";

const openResult = (s: Signal): number => (s.last_price === null ? 0 : s.last_price / s.entry - 1);

function followedNote(context: Context, signal: Signal): string | null {
  const matches = context.state?.portfolio?.matches;
  if (!matches) return null;
  const chosen = Object.entries(context.decisions.links).find(([, id]) => id === signal.id);
  const link = matches.linked.find((l) => l.signal_id === signal.id);
  if (link) return link.pct === null ? "La seguiste (sigue abierta)" : `La seguiste: ${percent(link.pct, 1, true)}${link.r === null ? "" : ` · ${rMultiple(link.r)}`}`;
  return chosen ? "La seguiste (según tu respuesta)" : null;
}

function Detail({ signal: s, tracking, context }: { signal: Signal; tracking: Tracking; context: Context }) {
  const bars = tracking.charts[s.id] ?? [];
  const levels = useMemo<Level[]>(() => [
    { price: s.entry, label: "Entrada", tone: "neutral" },
    { price: s.stop, label: "Stop", tone: "bad" },
    ...(s.target ? [{ price: s.target, label: "Objetivo", tone: "good" as const }] : []),
  ], [s]);
  const markers = useMemo<Marker[]>(() => [
    { time: s.entry_date, text: "Entra", side: "buy" },
    ...(s.exit_date ? [{ time: s.exit_date, text: "Sale", side: "sell" as const }] : []),
  ], [s]);
  const checks = tracking.checks[s.id] ?? [];
  const review = context.decisions.reviews[s.id];
  const set = (answer: "ok" | "fail") => context.decide({ ...context.decisions, reviews: { ...context.decisions.reviews, [s.id]: answer } });
  const note = followedNote(context, s);
  return (
    <>
      <a class="back" href="#/seguimiento">← Seguimiento</a>
      <h1>{s.symbol}</h1>
      <p>
        <Pill tone={s.status === "open" ? "warn" : "neutral"}>{s.status === "open" ? "Abierta" : `Cerrada: ${EXIT_REASONS[s.reason ?? ""] ?? s.reason}`}</Pill>{" "}
        <Pill tone="neutral">En prueba</Pill>
      </p>
      <Card><Candles bars={bars} levels={levels} markers={markers} label={`Velas de ${s.symbol} con la entrada y la salida`} /></Card>
      <Card>
        <div class="stats">
          <Stat label="Señal" value={day(s.signal_date)} />
          <Stat label="Entrada" value={number(s.entry, 4)} />
          <Stat label="Resultado" value={percent(s.pct ?? openResult(s), 1, true)} tone={toneOf(s.pct ?? openResult(s))} />
          {s.r !== null && <Stat label="En riesgo" value={rMultiple(s.r)} tone={toneOf(s.r)} />}
        </div>
        {note && <p class="banner info">{note}</p>}
      </Card>
      <Card title="Revisión">
        <ul class="list">
          {checks.map((c) => (
            <li key={c.rule} class="row">
              <div><strong>{c.rule}</strong><div class="muted small">{c.detail}</div></div>
              <Pill tone={c.passed ? "good" : "bad"}>{c.passed ? "✓" : "✗"}</Pill>
            </li>
          ))}
        </ul>
        <div class="buttons">
          <button class={review === "ok" ? "primary" : ""} aria-pressed={review === "ok"} onClick={() => set("ok")}>Cumple las reglas</button>
          <button class={review === "fail" ? "primary" : ""} aria-pressed={review === "fail"} onClick={() => set("fail")}>No las cumple</button>
        </div>
      </Card>
    </>
  );
}

function Row({ s, context }: { s: Signal; context: Context }) {
  const value = s.pct ?? openResult(s);
  const review = context.decisions.reviews[s.id];
  const note = followedNote(context, s);
  return (
    <li>
      <a class="row link" href={`#/seguimiento/${encodeURIComponent(s.id)}`}>
        <div>
          <strong>{s.symbol}</strong>{" "}
          {review && <Pill tone={review === "ok" ? "good" : "bad"}>{review === "ok" ? "Cumple" : "No cumple"}</Pill>}
          <div class="muted small">{day(s.entry_date)}{s.exit_date ? ` → ${day(s.exit_date)}` : " · abierta"}{note ? ` · ${note}` : ""}</div>
        </div>
        <div class={`right ${toneOf(value) ?? ""}`}>{percent(value, 1, true)}{s.r !== null && <div class="small">{rMultiple(s.r)}</div>}</div>
      </a>
    </li>
  );
}

export function Following(context: Context) {
  const { docs, param, reload } = context;
  return (
    <Loaded doc={docs.tracking} reload={reload} missing="El seguimiento aún no se ha ejecutado.">
      {(tracking) => {
        const selected = [...tracking.open, ...tracking.closed].find((s) => s.id === param);
        if (selected) return <Detail signal={selected} tracking={tracking} context={context} />;
        return (
          <>
            <h1>Seguimiento</h1>
            {tracking.strategies.length === 0 ? (
              <Empty title="No hay señales en seguimiento">
                Ninguna estrategia ha superado el laboratorio. Cuando una lo haga, sus señales aparecerán aquí en % y en R.
              </Empty>
            ) : (
              <>
                <p class="muted">Señales desde el {day(tracking.since)}. Sin dinero ficticio: solo porcentajes y múltiplos del riesgo.</p>
                <Card title="Estrategias">
                  <ul class="list">
                    {tracking.strategies.map((st) => (
                      <li key={st.id} class="row">
                        <div><strong>{st.name}</strong><div class="muted small">{st.f8.detail}</div></div>
                        <Pill tone={context.decisions.approvals[st.id] === "approved" ? "good" : "neutral"}>
                          {context.decisions.approvals[st.id] === "approved" ? "Aprobada" : "En prueba"}
                        </Pill>
                      </li>
                    ))}
                  </ul>
                </Card>
                {tracking.pending.length > 0 && (
                  <Card title="Entran en la próxima apertura"><p>{tracking.pending.map((p) => p.symbol).join(" · ")}</p></Card>
                )}
                <Card title={`Abiertas (${tracking.open.length})`}>
                  {tracking.open.length === 0 ? <Empty title="Ninguna abierta" /> : <ul class="list">{tracking.open.map((s) => <Row key={s.id} s={s} context={context} />)}</ul>}
                </Card>
                <Card title={`Cerradas (${tracking.closed.length})`}>
                  {tracking.closed.length === 0 ? <Empty title="Ninguna cerrada todavía" /> : <ul class="list">{tracking.closed.slice(0, 40).map((s) => <Row key={s.id} s={s} context={context} />)}</ul>}
                </Card>
              </>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

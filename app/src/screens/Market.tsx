import { useMemo } from "preact/hooks";
import type { Context } from "../app";
import { Candles, type Level } from "../components/Chart";
import { Card, Empty, Loaded, Pill, Stat } from "../components/ui";
import { money, percent } from "../lib/format";
import { sizeInEuros } from "../lib/logic";
import type { Candidate, Portfolio } from "../lib/types";

function Pipeline({ candidate }: { candidate: Candidate }) {
  return (
    <ol class="pipeline" aria-label="Tubería">
      {candidate.stages.map((s) => (
        <li key={s.id} class={s.state} title={`${s.label}: ${s.reason}`}>
          <span class="sr">{`${s.label}: ${s.state === "pass" ? "superada" : s.state === "block" ? "bloqueada" : "sin evaluar"}`}</span>
        </li>
      ))}
    </ol>
  );
}

function Detail({ candidate: c, portfolio }: { candidate: Candidate; portfolio: Portfolio | null | undefined }) {
  const levels = useMemo<Level[]>(() => [
    ...(c.entry ? [{ price: c.entry, label: "Entrada", tone: "neutral" as const }] : []),
    ...(c.stop ? [{ price: c.stop, label: "Stop", tone: "bad" as const }] : []),
    ...(c.target ? [{ price: c.target, label: "Objetivo", tone: "good" as const }] : []),
  ], [c]);
  const euros = sizeInEuros(c.size_fraction, portfolio);
  const sim = c.simulation;
  return (
    <>
      <a class="back" href="#/mercado">← Candidatas</a>
      <h1>{c.symbol}</h1>
      <p>
        <Pill tone={c.status === "ready" ? "good" : "bad"}>{c.status === "ready" ? "Pasa la tubería" : "Bloqueada"}</Pill>{" "}
        <Pill tone="warn">Sin estrategia validada</Pill>
      </p>
      <Card>
        <Candles bars={c.bars} levels={levels} label={`Velas de ${c.symbol} con entrada, stop y objetivo`} />
      </Card>
      <Card title="Tubería">
        <ul class="list">
          {c.stages.map((s) => (
            <li key={s.id} class="row">
              <div><strong>{s.label}</strong><div class="muted small">{s.reason}</div></div>
              <Pill tone={s.state === "pass" ? "good" : s.state === "block" ? "bad" : "neutral"}>
                {s.state === "pass" ? "✓" : s.state === "block" ? "Bloquea" : "—"}
              </Pill>
            </li>
          ))}
        </ul>
      </Card>
      {c.entry !== null && c.stop !== null && c.target !== null && (
        <Card title="Plan orientativo">
          <div class="stats">
            <Stat label="Entrada (último cierre)" value={money(c.entry, c.currency)} />
            <Stat label="Stop" value={money(c.stop, c.currency)} />
            <Stat label="Objetivo (2 R)" value={money(c.target, c.currency)} />
            <Stat label="Tamaño" value={percent(c.size_fraction)} />
            {euros !== null && <Stat label="Sobre tu cartera" value={money(euros, "EUR")} />}
          </div>
          <p class="muted small">{c.size_note}. La entrada real sería la próxima apertura.</p>
        </Card>
      )}
      {sim && (
        <Card title={`Simulación a ${sim.horizon} velas`}>
          <div class="stats">
            <Stat label="Antes el objetivo" value={percent(sim.p_target)} />
            <Stat label="Antes el stop" value={percent(sim.p_stop)} />
            <Stat label="Ninguno" value={percent(sim.p_neither)} />
            <Stat label="Precio mediano al final" value={money(sim.price_median, c.currency)} />
          </div>
          <p class="muted small">
            {sim.paths.toLocaleString("es-ES")} caminos con velas del último año. 9 de cada 10 acaban entre {money(sim.price_low, c.currency)} y{" "}
            {money(sim.price_high, c.currency)}. No es una predicción.
          </p>
        </Card>
      )}
    </>
  );
}

export function Market({ docs, state, param, reload }: Context) {
  return (
    <Loaded doc={docs.market} reload={reload} missing="El escáner aún no se ha ejecutado.">
      {(market) => {
        const selected = market.candidates.find((c) => c.symbol === param);
        if (selected) return <Detail candidate={selected} portfolio={state?.portfolio} />;
        const ready = market.candidates.filter((c) => c.status === "ready").length;
        return (
          <>
            <h1>Mercado</h1>
            <p class="muted">
              {market.scanned} símbolos revisados · {market.candidates.length} detectados · {ready} pasan la tubería. Una detección no es una
              estrategia validada.
            </p>
            {market.candidates.length === 0 ? (
              <Empty title="Sin candidatas hoy">Ningún gráfico cumple las reglas del escáner.</Empty>
            ) : (
              <ul class="list cards">
                {market.candidates.map((c) => {
                  const blocked = c.stages.find((s) => s.state === "block");
                  return (
                    <li key={c.symbol}>
                      <a class="card link" href={`#/mercado/${encodeURIComponent(c.symbol)}`}>
                        <div class="row">
                          <div><strong>{c.symbol}</strong><div class="muted small">{c.setups.join(" · ")}</div></div>
                          <div class="right">
                            <strong>{money(c.close, c.currency)}</strong>
                            <div><Pill tone={blocked ? "bad" : "warn"}>{blocked ? blocked.label : "Pasa filtros"}</Pill></div>
                          </div>
                        </div>
                        <Pipeline candidate={c} />
                        {blocked && <div class="muted small">{blocked.reason}</div>}
                      </a>
                    </li>
                  );
                })}
              </ul>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

import type { Context } from "../app";
import { PushCard } from "../components/PushCard";
import { Card, Empty, Loaded, Pill } from "../components/ui";
import { day } from "../lib/format";
import { pendingDecisions, type Pending } from "../lib/logic";
import type { Regime } from "../lib/types";

const TONE: Record<string, "good" | "bad" | "warn" | "neutral"> = { alcista: "good", bajista: "bad", mixto: "warn" };

function RegimeRow({ label, regime }: { label: string; regime: Regime | undefined }) {
  if (!regime) return null;
  return (
    <li class="row">
      <div>
        <strong>{label}</strong>
        <div class="muted small">{regime.detail}</div>
      </div>
      <Pill tone={TONE[regime.state] ?? "neutral"}>{regime.state}</Pill>
    </li>
  );
}

function Decision({ item, context }: { item: Pending; context: Context }) {
  const { decisions, decide } = context;
  if (item.type === "strategy") {
    const set = (answer: "approved" | "rejected") => decide({ ...decisions, approvals: { ...decisions.approvals, [item.id]: answer } });
    return (
      <li class="decision">
        <p><strong>{item.name}</strong> ha superado el seguimiento ({item.detail}).</p>
        <p class="muted small">Aprobar solo destaca sus señales. No compra ni vende nada.</p>
        <div class="buttons">
          <button class="primary" onClick={() => set("approved")}>Aprobar</button>
          <button onClick={() => set("rejected")}>Descartar</button>
        </div>
      </li>
    );
  }
  const set = (choice: string) => decide({ ...decisions, links: { ...decisions.links, [item.id]: choice } });
  return (
    <li class="decision">
      <p>Compra de <strong>{item.symbol}</strong> del {day(item.bought)}: ¿seguía alguna señal?</p>
      <div class="buttons">
        {item.options.map((id) => <button key={id} onClick={() => set(id)}>Señal del {day(id.split(":")[2] ?? "")}</button>)}
        <button onClick={() => set("none")}>Ninguna</button>
      </div>
    </li>
  );
}

export function Today(context: Context) {
  const { docs, state, decisions, reload, mode, seal } = context;
  const tracking = docs.tracking.status === "ok" ? docs.tracking.data : null;
  const pending = pendingDecisions(tracking, state?.portfolio, decisions);
  const portfolio = state?.portfolio;

  return (
    <>
      <h1>Hoy</h1>
      <Card title="Espera tu decisión" aside={docs.tracking.status !== "loading" && pending.length > 0 ? <Pill tone="warn">{pending.length}</Pill> : null}>
        {docs.tracking.status === "loading" ? (
          <div role="status" aria-label="Cargando" class="skeleton" />
        ) : pending.length === 0 ? (
          <Empty title="Nada espera tu decisión" />
        ) : (
          <ul class="list">{pending.map((item) => <Decision key={item.id} item={item} context={context} />)}</ul>
        )}
      </Card>

      <Loaded doc={docs.market} reload={reload} missing="El escáner aún no se ha ejecutado.">
        {(market) => {
          const alerts = [
            ...(portfolio?.braked ? [{ code: "brake", text: "Freno activado: la cartera cayó un 10 % desde su máximo. No abras posiciones nuevas." }] : []),
            ...market.alerts.filter((a) => a.code !== "stale"),
          ];
          return (
            <>
              <Card title="Avisos">
                {alerts.length === 0 ? <Empty title="Sin avisos" /> : (
                  <ul class="list">{alerts.map((a) => <li key={a.text} class="row"><span>{a.text}</span></li>)}</ul>
                )}
              </Card>
              <Card title="Régimen del mercado">
                <ul class="list">
                  <RegimeRow label="Bolsa" regime={market.regime.equity} />
                  <RegimeRow label="Cripto" regime={market.regime.crypto} />
                  {market.regime.crypto_health && (
                    <li class="row">
                      <div><strong>Salud cripto</strong><div class="muted small">0 = defensivo, 100 = riesgo</div></div>
                      <Pill tone={market.regime.crypto_health.score < 40 ? "bad" : "neutral"}>{Math.round(market.regime.crypto_health.score)}/100</Pill>
                    </li>
                  )}
                </ul>
              </Card>
              <Card title="Agenda">
                {market.agenda.length === 0 ? <Empty title="Sin fechas señaladas" /> : (
                  <ul class="list">
                    {market.agenda.slice(0, 6).map((e) => (
                      <li key={`${e.d}${e.e}`} class="row">
                        <div><strong>{e.e}</strong><div class="muted small">{day(e.d)}</div></div>
                        {e.imp && <Pill tone={e.imp === "alto" ? "warn" : "neutral"}>impacto {e.imp}</Pill>}
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              {market.news.summary && <Card title="Noticias"><p>{market.news.summary}</p></Card>}
            </>
          );
        }}
      </Loaded>
      {mode === "private" && state && <PushCard state={state} seal={seal} />}
    </>
  );
}

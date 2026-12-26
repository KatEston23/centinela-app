import type { Context } from "../app";
import { Card, Empty, Pill, Stat, toneOf } from "../components/ui";
import { amount, day, number, percent } from "../lib/format";
import { statementAge } from "../lib/logic";

function Bars({ groups }: { groups: { name: string; weight: number }[] }) {
  return (
    <ul class="list">
      {groups.map((g) => (
        <li key={g.name}>
          <div class="row"><span>{g.name}</span><span>{percent(g.weight)}</span></div>
          <div class="bar" aria-hidden="true"><i style={{ width: `${Math.min(100, g.weight * 100)}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}

export function Wallet({ state, mode }: Context) {
  const portfolio = state?.portfolio;
  if (!portfolio || portfolio.positions.length + (portfolio.robot ? 1 : 0) === 0) {
    return (
      <>
        <h1>Cartera</h1>
        <Empty title={mode === "public" ? "La cartera está cifrada" : "Sin cartera cargada"}>
          {mode === "public"
            ? "Vuelve al inicio y desbloquea con tu clave para verla."
            : "Importa el extracto de cuenta de Revolut para ver posiciones, reparto y concentración."}
        </Empty>
      </>
    );
  }
  const positions = [...portfolio.positions].sort((a, b) => (b.value_eur ?? 0) - (a.value_eur ?? 0));
  const invested = positions.reduce((sum, p) => sum + (p.pnl_eur === null ? 0 : (p.cost_eur ?? 0)), 0);
  const pnl = positions.reduce((sum, p) => sum + (p.pnl_eur ?? 0), 0);
  const robot = portfolio.robot;
  const total = portfolio.total_eur;
  const kinds = [
    { name: "Acciones y ETF", weight: total ? positions.filter((p) => p.kind !== "crypto").reduce((s, p) => s + (p.value_eur ?? 0), 0) / total : 0 },
    { name: "Cripto", weight: total ? portfolio.crypto_eur / total : 0 },
    ...(robot ? [{ name: "Robo-Advisor", weight: total ? robot.value / total : 0 }] : []),
  ];

  return (
    <>
      <h1>Cartera</h1>
      <Card>
        <p class="total">{amount(total, "EUR")}</p>
        <div class="stats">
          <Stat label="Resultado de posiciones" value={amount(pnl, "EUR")} tone={toneOf(pnl)} />
          <Stat label="En porcentaje" value={invested ? percent(pnl / invested, 1, true) : "—"} tone={toneOf(pnl)} />
          <Stat label="Caída desde el máximo" value={percent(portfolio.drawdown)} />
        </div>
        <p class="muted small">Valorada con cierres del {day(portfolio.at)}.</p>
        {portfolio.braked && <p class="banner bad">Freno activado: no abras posiciones nuevas. Salir siempre se puede.</p>}
        {portfolio.unpriced.length > 0 && <p class="banner warn">Sin precio: {portfolio.unpriced.join(", ")}. El total está incompleto.</p>}
      </Card>

      {portfolio.statement_date && (
        <p class={`banner ${statementAge(portfolio.statement_date, new Date()).old && mode !== "demo" ? "warn" : ""}`}>
          Último extracto: {day(portfolio.statement_date)}
          {statementAge(portfolio.statement_date, new Date()).old && mode !== "demo" ? " · tiene más de 14 días: sube uno nuevo a Drive." : "."}
        </p>
      )}
      {portfolio.drive_error && <p class="banner warn">No se pudo leer Drive: se muestra lo último que se trajo.</p>}
      {(portfolio.warnings ?? []).map((w) => <p class="banner bad" key={w}>{w}</p>)}

      <Card title="Posiciones">
        <ul class="list">
          {positions.map((p) => (
            <li key={`${p.source}${p.symbol}`} class="row">
              <div>
                <strong>{p.symbol}</strong>{" "}
                {portfolio.over_limit.includes(p.symbol) && <Pill tone="warn">concentrada</Pill>}
                <div class="muted small">{number(p.qty, 6)} · {p.source} · {percent(p.weight)}</div>
                {!!p.fees_eur && p.pnl_net_eur != null && (
                  <div class="muted small">Comisiones {amount(p.fees_eur)} · neto {amount(p.pnl_net_eur)}</div>
                )}
              </div>
              <div class="right">
                <strong>{p.value_eur === null ? "sin precio" : amount(p.value_eur, "EUR")}</strong>
                {p.pnl_eur !== null && <div class={`small ${toneOf(p.pnl_eur) ?? ""}`}>{amount(p.pnl_eur, "EUR")}</div>}
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <Card title="Reparto y concentración">
        <Bars groups={kinds} />
        {portfolio.crypto_over_limit && <p class="banner warn">La cripto supera el 30 % de la cartera.</p>}
        {portfolio.over_limit.length > 0 && <p class="muted small">Por encima del 15 % en un solo valor: {portfolio.over_limit.join(", ")}.</p>}
      </Card>

      {robot && (
        <Card title="Robo-Advisor">
          <div class="stats">
            <Stat label="Valor" value={amount(robot.value, "EUR")} />
            <Stat label="Aportado" value={amount(robot.invested, "EUR")} />
            <Stat label="Resultado" value={amount(robot.pnl, "EUR")} tone={toneOf(robot.pnl)} />
            <Stat label="Efectivo" value={amount(robot.cash, "EUR")} />
          </div>
          <div class="spaced"><Bars groups={robot.by_class} /></div>
        </Card>
      )}

      {(portfolio.realized?.length ?? 0) > 0 && (
        <Card title="Resultado ya realizado">
          <ul class="list">
            {portfolio.realized!.map((r) => (
              <li key={`${r.symbol}${r.currency}`} class="row">
                <div>
                  <strong>{r.symbol}</strong> {r.closed && <Pill tone="neutral">cerrada</Pill>}
                  <div class="muted small">Bruto {amount(r.gross, r.currency)} · comisiones {amount(r.fees, r.currency)}</div>
                </div>
                <div class={`right ${toneOf(r.net) ?? ""}`}><strong>{amount(r.net, r.currency)}</strong><div class="small muted">neto</div></div>
              </li>
            ))}
          </ul>
          {(portfolio.withholding?.length ?? 0) > 0 && (
            <p class="muted small">Retenciones en dividendos: {portfolio.withholding!.map((w) => amount(w.amount, w.currency)).join(" · ")}.</p>
          )}
        </Card>
      )}

      {state.watch.length > 0 && <Card title="En vigilancia"><p>{state.watch.map((w) => w.symbol).join(" · ")}</p></Card>}
    </>
  );
}

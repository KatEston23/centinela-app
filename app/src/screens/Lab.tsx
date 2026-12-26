import { useMemo } from "preact/hooks";
import type { Context } from "../app";
import { Lines, type Line } from "../components/Chart";
import { Card, Empty, Loaded, Pill, Stat, toneOf } from "../components/ui";
import { day, number, percent, rMultiple } from "../lib/format";
import { EXIT_REASONS, monthlyGrid } from "../lib/logic";
import type { Lab, StrategyReport } from "../lib/types";

const MONTHS = ["E", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];

function Verdict({ s }: { s: StrategyReport }) {
  return s.died_at === null ? <Pill tone="good">Superviviente</Pill> : <Pill tone="bad">Cae en {s.died_at}</Pill>;
}

function Detail({ s, bias }: { s: StrategyReport; bias: string }) {
  const lines = useMemo<Line[]>(() => [
    { label: "Estrategia", tone: "accent", points: s.equity },
    { label: "Comprar y mantener", tone: "muted", points: s.benchmark_equity },
  ], [s]);
  return (
    <>
      <a class="back" href="#/laboratorio">← Laboratorio</a>
      <h1>{s.name}</h1>
      <p><Verdict s={s} /></p>
      <p>{s.description}</p>
      <Card title="Filtros">
        <ul class="list">
          {s.gates.map((g) => (
            <li key={g.id} class="row">
              <div><strong>{g.id} · {g.label}</strong><div class="muted small">{g.detail}</div></div>
              <Pill tone={g.passed ? "good" : "bad"}>{g.passed ? "✓" : "✗"}</Pill>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Curva (entrenamiento y validación)">
        <Lines lines={lines} log label="Patrimonio de la estrategia frente a comprar y mantener, empezando en 1" />
        <div class="stats">
          <Stat label="Rentabilidad" value={percent(s.total_return, 0, true)} tone={toneOf(s.total_return)} />
          <Stat label="Caída máxima" value={percent(s.drawdown)} />
          <Stat label="Comprar y mantener" value={percent(s.benchmark.total_return, 0, true)} />
          <Stat label="Su caída máxima" value={percent(s.benchmark.drawdown)} />
        </div>
        <p class="muted small">Escala logarítmica: la misma distancia vertical es la misma variación en %.</p>
        <p class="muted small">{bias}</p>
      </Card>
      <Card title="Operaciones">
        <table>
          <thead><tr><th scope="col">Medida</th><th scope="col">Entren.</th><th scope="col">Validación</th></tr></thead>
          <tbody>
            <tr><th scope="row">Número</th><td>{s.stats.train.trades}</td><td>{s.stats.validation.trades}</td></tr>
            <tr><th scope="row">Media neta</th><td>{percent(s.stats.train.expectancy, 2, true)}</td><td>{percent(s.stats.validation.expectancy, 2, true)}</td></tr>
            <tr><th scope="row">Sin costes</th><td>{percent(s.stats.train.gross_expectancy, 2, true)}</td><td>{percent(s.stats.validation.gross_expectancy, 2, true)}</td></tr>
            <tr><th scope="row">Aciertos</th><td>{percent(s.stats.train.win_rate, 0)}</td><td>{percent(s.stats.validation.win_rate, 0)}</td></tr>
            <tr><th scope="row">F. beneficio</th><td>{number(s.stats.train.profit_factor)}</td><td>{number(s.stats.validation.profit_factor)}</td></tr>
          </tbody>
        </table>
        <p class="muted small">Solo ETF y cripto grandes: {s.core_only.trades} operaciones, media {percent(s.core_only.expectancy, 2, true)}.</p>
      </Card>
      <Card title="Meses (%)">
        <table class="months">
          <thead><tr><th scope="col">Año</th>{MONTHS.map((m, i) => <th scope="col" key={i}>{m}</th>)}</tr></thead>
          <tbody>
            {monthlyGrid(s.monthly).map((row) => (
              <tr key={row.year}>
                <th scope="row">{row.year.slice(2)}</th>
                {row.months.map((v, i) => <td key={i} class={v === null ? "" : (toneOf(v) ?? "")}>{v === null ? "" : number(Math.round(v * 100) || 0, 0)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <Card title="Últimas operaciones de validación">
        <ul class="list">
          {[...s.trades_sample].reverse().slice(0, 12).map((t) => (
            <li key={`${t.symbol}${t.entry_date}`} class="row">
              <div><strong>{t.symbol}</strong><div class="muted small">{day(t.entry_date)} → {day(t.exit_date)} · {EXIT_REASONS[t.reason] ?? t.reason}</div></div>
              <div class={`right ${toneOf(t.return) ?? ""}`}>{percent(t.return, 1, true)}<div class="small">{rMultiple(t.r)}</div></div>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function Overview({ lab }: { lab: Lab }) {
  const top = lab.funnel[0]?.entered || 1;
  return (
    <>
      <h1>Laboratorio</h1>
      <p class="muted">
        Resultados reales: {lab.data.symbols.length} símbolos, {day(lab.data.first_date)} – {day(lab.data.last_date)} · {lab.trials} pruebas registradas.
      </p>
      <Card title="Embudo">
        <ul class="list">
          {lab.funnel.map((f) => (
            <li key={f.id}>
              <div class="row"><span>{f.id} · {f.label}</span><span><strong>{f.passed}</strong> de {f.entered}</span></div>
              <div class="bar" aria-hidden="true"><i style={{ width: `${(100 * f.passed) / top}%` }} /></div>
            </li>
          ))}
        </ul>
        {lab.survivors.length === 0 && (
          <p class="banner info">Ninguna estrategia sobrevive. Es un resultado válido: no hay señales que seguir todavía.</p>
        )}
      </Card>
      <ul class="list cards">
        {lab.strategies.map((s) => (
          <li key={s.id}>
            <a class="card link" href={`#/laboratorio/${s.id}`}>
              <div class="row"><strong>{s.name}</strong><Verdict s={s} /></div>
              <div class="muted small">{s.gates[s.gates.length - 1]?.detail}</div>
            </a>
          </li>
        ))}
      </ul>
      <Card title="Banco de ideas">
        <ul class="list">
          {lab.ideas.map((i) => (
            <li key={i.title}><strong>{i.title}</strong><div class="small">{i.rule}</div><div class="muted small">Fuente: {i.source}</div></li>
          ))}
        </ul>
      </Card>
      <Card title="Cómo leerlo">
        <p class="small">{lab.bias_note}</p>
        <p class="muted small">
          Entrenamiento hasta {day(lab.partitions.train_end)}, validación hasta {day(lab.partitions.validation_end)}; después, reserva final de un
          solo uso. Las comisiones de Revolut Metal son supuestos por confirmar.
        </p>
        {lab.data.excluded.length > 0 && <p class="muted small">Fuera por datos defectuosos: {lab.data.excluded.map((e) => e.symbol).join(", ")}.</p>}
      </Card>
    </>
  );
}

export function LabScreen({ docs, param, reload }: Context) {
  return (
    <Loaded doc={docs.lab} reload={reload} missing="El laboratorio aún no se ha ejecutado.">
      {(lab) => {
        const selected = lab.strategies.find((s) => s.id === param);
        if (selected) return <Detail s={selected} bias={lab.bias_note} />;
        return lab.strategies.length ? <Overview lab={lab} /> : <Empty title="No hay estrategias" />;
      }}
    </Loaded>
  );
}

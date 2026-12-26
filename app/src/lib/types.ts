// Contratos con los documentos que genera Python (ver centinela/lab/report.py y signals/market.py).

export interface Bar { time: string; open: number; high: number; low: number; close: number }

export interface Stage { id: string; label: string; state: "pass" | "block" | "skipped"; reason: string }

export interface Simulation {
  p_target: number; p_stop: number; p_neither: number;
  price_low: number; price_median: number; price_high: number; paths: number; horizon: number;
}

export interface Candidate {
  symbol: string; kind: "equity" | "crypto"; currency: string; date: string; close: number; setups: string[];
  stages: Stage[]; status: "ready" | "blocked"; entry: number | null; stop: number | null; target: number | null;
  size_fraction: number; size_note: string; simulation: Simulation | null; bars: Bar[];
}

export interface Regime { state: string; detail: string }

export interface Market {
  generated_at: string; data_date: string; scanned: number; candidates: Candidate[];
  regime: { equity?: Regime; crypto?: Regime; crypto_health?: { score: number; zone: string; at: string } };
  alerts: { code: string; symbol: string; text: string }[];
  agenda: { d: string; e: string; imp?: string }[];
  news: { at?: string | null; summary?: string | null };
}

export interface Signal {
  id: string; strategy: string; symbol: string; signal_date: string; entry_date: string; entry: number; stop: number;
  target: number | null; status: "open" | "closed"; current_stop: number | null; bars_held: number;
  last_price: number | null; exit_date: string | null; exit: number | null; reason: string | null;
  pct: number | null; r: number | null;
}

export interface Check { rule: string; passed: boolean; detail: string }

export interface Tracking {
  since: string; strategies: { id: string; name: string; f8: Check }[]; open: Signal[]; closed: Signal[];
  pending: { strategy: string; symbol: string; signal_date: string }[];
  checks: Record<string, Check[]>; charts: Record<string, Bar[]>;
}

export interface Stats {
  trades: number; expectancy: number; gross_expectancy: number; profit_factor: number; win_rate: number;
  avg_bars: number; avg_r: number;
}

export interface StrategyReport {
  id: string; name: string; description: string; params: Record<string, number>; died_at: string | null;
  gates: { id: string; label: string; passed: boolean; detail: string }[];
  stats: { train: Stats; validation: Stats }; core_only: Stats; drawdown: number; total_return: number;
  benchmark: { drawdown: number; total_return: number };
  equity: [string, number][]; benchmark_equity: [string, number][]; monthly: Record<string, number>;
  trades_sample: { symbol: string; entry_date: string; exit_date: string; reason: string; return: number; r: number }[];
}

export interface Lab {
  generated_at: string; bias_note: string; trials: number; survivors: string[];
  data: { symbols: string[]; excluded: { symbol: string; reason: string }[]; first_date: string; last_date: string };
  partitions: { train_end: string; validation_end: string };
  funnel: { id: string; label: string; entered: number; passed: number }[];
  ideas: { title: string; source: string; rule: string; strategy: string }[];
  strategies: StrategyReport[];
}

export interface Position {
  symbol: string; label: string; qty: number; source: string; kind: string; currency: string;
  value_eur: number | null; cost_eur: number | null; pnl_eur: number | null; weight: number;
  fees_eur?: number | null; pnl_net_eur?: number | null;
}

export interface Portfolio {
  at: string; total_eur: number; crypto_eur: number; positions: Position[]; unpriced: string[];
  drawdown: number; braked: boolean; over_limit: string[]; crypto_over_limit: boolean;
  robot: null | {
    value: number; invested: number; cash: number; fees: number; pnl: number; pnl_pct: number | null;
    by_class: { name: string; weight: number }[]; by_region: { name: string; weight: number }[];
  };
  statement_date?: string | null; warnings?: string[]; drive_error?: string | null;
  realized?: { symbol: string; currency: string; gross: number; fees: number; net: number; closed: boolean }[];
  withholding?: { currency: string; amount: number }[];
  matches: null | {
    linked: { signal_id: string; symbol: string; entry_date: string; entry_price: number; pct: number | null; r: number | null }[];
    ambiguous: { key: string; symbol: string; signal_ids: string[] }[];
  };
}

export interface PushInfo { key?: string; subs?: { endpoint: string }[] }

export interface PrivateState {
  v: 2; at: string; watch: { symbol: string }[]; portfolio: Portfolio | null;
  push?: PushInfo | null; v1_extra?: { push?: PushInfo };
}

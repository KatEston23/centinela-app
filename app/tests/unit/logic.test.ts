import { describe, expect, it } from "vitest";
import { day, moment, money, number, percent, rMultiple } from "../../src/lib/format";
import { businessDays, isStale, monthlyGrid, NO_DECISIONS, pendingDecisions, sizeInEuros } from "../../src/lib/logic";
import type { Portfolio, Tracking } from "../../src/lib/types";

const flat = (s: string) => s.replace(/\s/g, " ");

describe("formatos es-ES", () => {
  it("dinero siempre con divisa y coma decimal", () => {
    expect(flat(money(1234.5, "EUR"))).toBe("1234,50 €");
    expect(flat(money(12345.5, "EUR"))).toBe("12.345,50 €");
    expect(flat(money(99, "USD"))).toBe("99,00 US$");
    expect(flat(money(0.012345, "EUR"))).toBe("0,0123 €");
  });
  it("porcentajes, números y R", () => {
    expect(flat(percent(0.1234))).toBe("12,3 %");
    expect(flat(percent(0.05, 1, true))).toBe("+5,0 %");
    expect(flat(percent(-0.05, 0, true))).toBe("-5 %");
    expect(number(3.14159, 2)).toBe("3,14");
    expect(flat(rMultiple(1.5))).toBe("+1,50 R");
  });
  it("fechas UTC convertidas solo al mostrar", () => {
    expect(day("2026-12-24")).toBe("24 dic 2026");
    expect(day("no")).toBe("—");
    expect(moment("2026-12-24T23:30:00Z", "Europe/Dublin")).toContain("23:30");
    expect(moment("2026-12-24T23:30:00Z", "Europe/Madrid")).toContain("25");
  });
});

describe("lógica", () => {
  it("cuenta días hábiles y detecta datos antiguos", () => {
    expect(businessDays("2026-12-24", "2026-12-28")).toBe(2);
    expect(isStale("2026-12-24", new Date("2026-12-28T12:00:00Z"))).toBe(false);
    expect(isStale("2026-12-24", new Date("2026-12-30T12:00:00Z"))).toBe(true);
  });
  it("no inventa un capital sin cartera o con precios que faltan", () => {
    expect(sizeInEuros(0.05, null)).toBeNull();
    expect(sizeInEuros(0.05, { total_eur: 2000, unpriced: [] } as unknown as Portfolio)).toBe(100);
    expect(sizeInEuros(0.05, { total_eur: 2000, unpriced: ["X"] } as unknown as Portfolio)).toBeNull();
  });
  it("solo pide decidir lo que de verdad está pendiente", () => {
    const tracking = {
      strategies: [
        { id: "a", name: "A", f8: { rule: "F8", passed: true, detail: "ok" } },
        { id: "b", name: "B", f8: { rule: "F8", passed: false, detail: "pocas" } },
      ],
    } as unknown as Tracking;
    const portfolio = { matches: { linked: [], ambiguous: [{ key: "X|2026-01-02", symbol: "X", signal_ids: ["s"] }] } } as unknown as Portfolio;
    expect(pendingDecisions(tracking, portfolio, NO_DECISIONS).map((p) => p.id)).toEqual(["a", "X|2026-01-02"]);
    const answered = { approvals: { a: "approved" as const }, links: { "X|2026-01-02": "none" }, reviews: {} };
    expect(pendingDecisions(tracking, portfolio, answered)).toEqual([]);
    expect(pendingDecisions(null, null, NO_DECISIONS)).toEqual([]);
  });
  it("ordena los meses por año", () => {
    const grid = monthlyGrid({ "2026-02": 0.02, "2025-12": -0.01 });
    expect(grid.map((r) => r.year)).toEqual(["2025", "2026"]);
    expect(grid[1]?.months[1]).toBe(0.02);
    expect(grid[0]?.months[11]).toBe(-0.01);
    expect(grid[0]?.months[0]).toBeNull();
  });
});

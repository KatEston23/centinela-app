import { describe, expect, it } from "vitest";
import { statementAge } from "../../src/lib/logic";

describe("fecha del último extracto", () => {
  it("avisa a partir de 15 días", () => {
    expect(statementAge("2026-12-01", new Date("2026-12-15T12:00:00Z"))).toEqual({ days: 14, old: false });
    expect(statementAge("2026-12-01", new Date("2026-12-16T12:00:00Z"))).toEqual({ days: 15, old: true });
  });
});

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { decrypt, encrypt, normaliseKey, WrongKeyError, type Envelope } from "../../src/lib/crypto";

const fixture = JSON.parse(readFileSync(new URL("../fixtures/data.enc.json", import.meta.url), "utf8")) as Envelope;

describe("cifrado en el dispositivo", () => {
  it("lee lo que cifra Python (datos inventados)", async () => {
    const state = (await decrypt(fixture, "demo clave 1234")) as { v: number; portfolio: { total_eur: number } };
    expect(state.v).toBe(2);
    expect(state.portfolio.total_eur).toBeGreaterThan(0);
  });
  it("clave errónea o fichero manipulado dan error", async () => {
    await expect(decrypt(fixture, "otra")).rejects.toBeInstanceOf(WrongKeyError);
    await expect(decrypt({ ...fixture, ct: `AAAA${fixture.ct.slice(4)}` }, "DEMO-CLAVE-1234")).rejects.toBeInstanceOf(WrongKeyError);
    await expect(decrypt({ ...fixture, iter: 1 }, "DEMO-CLAVE-1234")).rejects.toBeInstanceOf(WrongKeyError);
    await expect(decrypt(fixture, "")).rejects.toBeInstanceOf(WrongKeyError);
  });
  it("cifra y descifra ida y vuelta", async () => {
    const value = { texto: "acción €", n: [1, 2] };
    expect(await decrypt(await encrypt(value, "abc-123"), "ABC123")).toEqual(value);
    expect(normaliseKey(" ab-c 1 ")).toBe("ABC1");
  });
});

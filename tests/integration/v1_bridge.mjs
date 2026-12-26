// Puente para las pruebas: ejecuta código de la v1 (sin modificarlo) con datos sintéticos.
import { readFileSync } from "node:fs";

const [op] = process.argv.slice(2);
const input = JSON.parse(readFileSync(0, "utf8"));
const out = (v) => process.stdout.write(JSON.stringify(v));

if (op === "parse") {
  const { importRevolut, holdingsFromLedger } = await import("../../engine/parser.mjs");
  out(input.map((text) => {
    try { const rows = importRevolut(text); return { rows, holdings: holdingsFromLedger(rows) }; }
    catch (e) { return { error: String(e.message) }; }
  }));
} else if (op === "encrypt" || op === "decrypt") {
  const { encrypt, decrypt } = await import("../../engine/state.mjs");
  try { out({ ok: op === "encrypt" ? encrypt(input) : decrypt(input) }); }
  catch (e) { out({ error: String(e.message) }); }
} else if (op === "appencrypt") {
  // El cifrado de la app v2 (TypeScript), tal cual
  const { encrypt } = await import("../../app/src/lib/crypto.ts");
  out(await encrypt(input, process.env.PWA_KEY));
} else if (op === "vapidpublic") {
  const { vapidPublic } = await import("../../engine/webpush.mjs");
  out(vapidPublic(input));
} else if (op === "costbasis") {
  const { costBasis } = await import("../../engine/revx.mjs");
  out(await costBasis(input.asset, input.txs));
}

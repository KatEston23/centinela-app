import { useState } from "preact/hooks";
import { demoState, unlock, type Mode } from "../lib/store";
import type { PrivateState } from "../lib/types";

export function Unlock({ onOpen }: { onOpen: (mode: Mode, state: PrivateState | null, key: string) => void }) {
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const attempt = async (open: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await open();
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo abrir.");
      setBusy(false);
    }
  };

  return (
    <main class="unlock">
      <img src={`${import.meta.env.BASE_URL}icons/icon-192.png`} alt="" width="72" height="72" />
      <h1>Centinela</h1>
      <p class="muted">Tu cartera se descifra en este dispositivo. La clave no sale de aquí ni se guarda.</p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void attempt(async () => onOpen("private", await unlock(key), key));
        }}
      >
        <label for="key">Clave</label>
        <input id="key" type="password" autocomplete="current-password" value={key} onInput={(e) => setKey(e.currentTarget.value)} required />
        <button class="primary" type="submit" disabled={busy}>{busy ? "Abriendo…" : "Desbloquear"}</button>
      </form>
      {error && <p class="banner bad" role="alert">{error}</p>}
      <div class="unlock-alt">
        <button onClick={() => void attempt(async () => onOpen("demo", await demoState(), ""))} disabled={busy}>Ver demostración</button>
        <button onClick={() => onOpen("public", null, "")} disabled={busy}>Solo datos públicos</button>
      </div>
      <p class="muted small">No envía órdenes. No es asesoramiento financiero.</p>
    </main>
  );
}

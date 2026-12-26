import { useEffect, useState } from "preact/hooks";
import type { Envelope } from "../lib/crypto";
import { currentSubscription, deviceName, knownEndpoints, needsInstall, pushSupported, serverKey, subscribe } from "../lib/push";
import type { PrivateState } from "../lib/types";
import { Card } from "./ui";

export function PushCard({ state, seal }: { state: PrivateState; seal: (value: unknown) => Promise<Envelope> }) {
  const [endpoint, setEndpoint] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const key = serverKey(state);

  useEffect(() => {
    void currentSubscription().then((s) => setEndpoint(s?.endpoint ?? null));
  }, []);

  const activate = async () => {
    setMessage("");
    try {
      const subscription = await subscribe(key!);
      setEndpoint(subscription.endpoint);
      const envelope = await seal({ op: "push-sub", sub: subscription.toJSON(), dev: deviceName(), at: new Date().toISOString() });
      setCode(JSON.stringify(envelope));
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "No se pudieron activar.");
    }
  };

  const deactivate = async () => {
    await (await currentSubscription())?.unsubscribe();
    setEndpoint(null);
    setCode("");
    setMessage("Avisos desactivados en este dispositivo.");
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setMessage("Código copiado.");
    } catch {
      setMessage("No se pudo copiar: mantén pulsado el código y cópialo.");
    }
  };

  const preview = async () => {
    const registration = await navigator.serviceWorker.ready;
    await registration.showNotification("Centinela", { body: "Así se verán tus avisos.", icon: "icons/icon-192.png", tag: "prueba" });
  };

  const known = endpoint !== null && knownEndpoints(state).includes(endpoint);

  return (
    <Card title="Avisos en el móvil">
      {!pushSupported() ? (
        <p class="muted small">Este navegador no admite avisos.</p>
      ) : needsInstall() ? (
        <p class="muted small">En iPhone, primero añade la app a la pantalla de inicio (Compartir → Añadir a pantalla de inicio) y ábrela desde allí.</p>
      ) : !key ? (
        <p class="muted small">Todavía no hay clave de avisos en tus datos.</p>
      ) : !endpoint ? (
        <>
          <p class="small">Caídas y subidas fuertes de lo que tienes, stops, señales y un resumen por la mañana. Solo porcentajes, cifrados de extremo a extremo.</p>
          <div class="buttons"><button class="primary" onClick={() => void activate()}>Activar avisos en este dispositivo</button></div>
        </>
      ) : (
        <>
          <p class="small">{known ? "Este dispositivo ya recibe avisos." : "Falta dar de alta este dispositivo."}</p>
          {!known && !code && <div class="buttons"><button class="primary" onClick={() => void activate()}>Generar código de alta</button></div>}
          {code && (
            <>
              <label class="small" for="push-code">Código de alta</label>
              <textarea id="push-code" readOnly rows={4} value={code} onFocus={(e) => e.currentTarget.select()} />
              <p class="muted small">Cópialo y pégalo en tu repositorio privado → Actions → «v2 privado» → Run workflow. Va cifrado con tu clave.</p>
              <div class="buttons"><button class="primary" onClick={() => void copy()}>Copiar código</button></div>
            </>
          )}
          <div class="buttons">
            <button onClick={() => void preview()}>Ver un aviso de prueba</button>
            <button onClick={() => void deactivate()}>Desactivar aquí</button>
          </div>
        </>
      )}
      {message && <p class="banner info" role="status">{message}</p>}
    </Card>
  );
}

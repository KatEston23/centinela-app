// Descifrado en el dispositivo (WebCrypto). Mismo sobre que centinela/state/crypto.py y engine/state.mjs.

export interface Envelope { v: number; kdf: string; iter: number; salt: string; iv: string; ct: string }

export class WrongKeyError extends Error {
  constructor() {
    super("Clave incorrecta o fichero dañado.");
  }
}

export const normaliseKey = (key: string): string => key.replace(/[^A-Za-z0-9]/g, "").toUpperCase();

const fromBase64 = (text: string): Uint8Array<ArrayBuffer> => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
const toBase64 = (bytes: Uint8Array): string => btoa(Array.from(bytes, (b) => String.fromCharCode(b)).join(""));

async function deriveKey(passphrase: string, salt: Uint8Array<ArrayBuffer>, iterations: number): Promise<CryptoKey> {
  const material = await crypto.subtle.importKey("raw", new TextEncoder().encode(normaliseKey(passphrase)), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt, iterations },
    material, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"],
  );
}

export async function decrypt(envelope: Envelope, passphrase: string): Promise<unknown> {
  if (!(envelope.iter >= 100_000 && envelope.iter <= 5_000_000) || !normaliseKey(passphrase)) throw new WrongKeyError();
  try {
    const key = await deriveKey(passphrase, fromBase64(envelope.salt), envelope.iter);
    const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: fromBase64(envelope.iv) }, key, fromBase64(envelope.ct));
    return JSON.parse(new TextDecoder().decode(plain));
  } catch {
    throw new WrongKeyError();
  }
}

export async function encrypt(value: unknown, passphrase: string): Promise<Envelope> {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await deriveKey(passphrase, salt, 210_000);
  const sealed = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(JSON.stringify(value)));
  return { v: 1, kdf: "PBKDF2-SHA256", iter: 210_000, salt: toBase64(salt), iv: toBase64(iv), ct: toBase64(new Uint8Array(sealed)) };
}

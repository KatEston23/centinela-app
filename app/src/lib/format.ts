// Formatos es-ES. Las fechas llegan en UTC y se convierten solo al mostrar.

const LOCALE = "es-ES";

export function money(value: number, currency: string, maxDigits = 2): string {
  const digits = Math.abs(value) < 1 && value !== 0 ? Math.max(maxDigits, 4) : maxDigits;
  return new Intl.NumberFormat(LOCALE, {
    style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: digits,
  }).format(value);
}

/** Importe de la cartera: siempre dos decimales (`money` añade más a precios por debajo de 1). */
export function amount(value: number, currency = "EUR"): string {
  return new Intl.NumberFormat(LOCALE, { style: "currency", currency, maximumFractionDigits: 2 }).format(value);
}

/** Precio en un eje: decimales fijos (4 por debajo de 1). */
export function price(value: number): string {
  const digits = Math.abs(value) < 1 ? 4 : 2;
  return new Intl.NumberFormat(LOCALE, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
}

export function number(value: number, digits = 2): string {
  return new Intl.NumberFormat(LOCALE, { maximumFractionDigits: digits }).format(value);
}

export function percent(value: number, digits = 1, signed = false): string {
  return new Intl.NumberFormat(LOCALE, {
    style: "percent", minimumFractionDigits: digits, maximumFractionDigits: digits,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(value);
}

export function rMultiple(value: number): string {
  return `${new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero" }).format(value)} R`;
}

export function day(iso: string): string {
  const date = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  return Number.isNaN(date.getTime())
    ? "—"
    : new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(date);
}

export function moment(iso: string, timeZone?: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? "—"
    : new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone }).format(date);
}

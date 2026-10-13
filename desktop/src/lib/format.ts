// Accounting presentation, applied to the strings the API sends.

export function money(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  const amount = Number(value);
  if (!Number.isFinite(amount)) return value;
  if (amount === 0) return "–";

  const rendered = Math.abs(amount).toLocaleString("en-PK", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return amount < 0 ? `(${rendered})` : rendered;
}

export function quantity(value: string | null | undefined): string {
  if (!value) return "";
  const amount = Number(value);
  if (!Number.isFinite(amount)) return value;
  // Quantities are held to four places but almost always whole; trailing
  // zeros on a count of cartons are noise.
  return amount.toLocaleString("en-PK", { maximumFractionDigits: 4 });
}

export function isNegative(value: string | null | undefined): boolean {
  return value !== null && value !== undefined && Number(value) < 0;
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function when(value: string | null | undefined): string {
  if (!value) return "";
  return value.replace("T", " ").slice(0, 16);
}

/** Sentence case for a machine-generated label such as an audit action. */
export function humanise(value: string): string {
  const spaced = value.replace(/[._]/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

const money2 = new Intl.NumberFormat("en-AU", { style: "currency", currency: "AUD" });
const money0 = new Intl.NumberFormat("en-AU", { style: "currency", currency: "AUD", maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat("en-AU", { notation: "compact", maximumFractionDigits: 1 });

export const money = (v: number | null | undefined) => (v == null ? "–" : money2.format(v));
export const moneyRound = (v: number | null | undefined) => (v == null ? "–" : money0.format(v));
export const moneyCompact = (v: number) => `$${compact.format(v)}`;
export const pct = (v: number, digits = 0) => `${(v * 100).toFixed(digits)}%`;
export const titleCase = (s: string) => s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
export const sentence = (s: string) => {
  const t = s.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

/** The API stores UTC times without a zone suffix; treat them as UTC. */
function parse(iso: string) {
  return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
}

export function dateTime(iso: string | null | undefined) {
  if (!iso) return "–";
  return parse(iso).toLocaleString("en-AU", { dateStyle: "medium", timeStyle: "short" });
}

export function date(iso: string | null | undefined) {
  if (!iso) return "–";
  const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(`${iso}T00:00:00`) : parse(iso);
  return d.toLocaleDateString("en-AU", { day: "numeric", month: "short", year: "numeric" });
}

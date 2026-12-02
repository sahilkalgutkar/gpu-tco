export const usd = (x: number, digits = 2) =>
  `$${x.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;

export const pct = (x: number, digits = 0) => `${(x * 100).toFixed(digits)}%`;

export const signedPct = (x: number, digits = 1) =>
  `${x > 0 ? "+" : x < 0 ? "−" : "±"}${Math.abs(x * 100).toFixed(digits)}%`;

export function compactUsd(x: number): string {
  if (Math.abs(x) >= 1e6) {
    return `$${(x / 1e6).toLocaleString("en-US", { maximumFractionDigits: 2 })}M`;
  }
  if (Math.abs(x) >= 1e4) {
    return `$${(x / 1e3).toLocaleString("en-US", { maximumFractionDigits: 0 })}K`;
  }
  return usd(x, 0);
}

/** Format an input value in its own unit, for tables and slider readouts. */
export function formatInput(value: number, unit: string): string {
  switch (unit) {
    case "USD/kWh":
      return `${(value * 100).toFixed(2)}¢/kWh`;
    case "USD/kW/month":
      return `${usd(value, Number.isInteger(value) ? 0 : 2)}/kW/mo`;
    case "fraction":
      return pct(value, value > 0 && value < 0.1 ? 1 : 0);
    case "fraction/year":
      return `${pct(value, 2)}/yr`;
    case "years":
      return `${Number.isInteger(value) ? value : value.toFixed(1)} yr`;
    case "ratio":
      return value.toFixed(2);
    case "USD":
      return compactUsd(value);
    case "kW":
      return `${value.toLocaleString("en-US", { maximumFractionDigits: 1 })} kW`;
    default:
      return String(value);
  }
}

export function formatDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

/** Round tick values for an axis from 0 to at least `max`. */
export function niceTicks(max: number, target = 5): number[] {
  if (max <= 0) return [0];
  const raw = max / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  // 1-2-5 steps only: a 2.5 step puts ticks at $2.50 and $7.50, which read badly as dollars.
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const ticks: number[] = [];
  for (let i = 0; i * step <= max + step * 1e-9; i++) ticks.push(Number((i * step).toFixed(10)));
  if (ticks[ticks.length - 1] < max) ticks.push(Number((ticks.length * step).toFixed(10)));
  return ticks;
}

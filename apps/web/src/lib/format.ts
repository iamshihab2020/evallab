const DATE_TIME_FMT = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

export function formatDateTime(iso: string): string {
  try {
    return DATE_TIME_FMT.format(new Date(iso));
  } catch {
    return iso;
  }
}

// Pass rates are shown to one decimal: with 30 cases each case moves the rate
// by 3.3 points, so whole percents hide real differences.
const tenths = (rate: number) => Math.round(rate * 1000);

/** A 0-1 rate as a percentage number: 0.6333 -> 63.3, 0.6 -> 60. */
export function toPct(rate: number): number {
  return tenths(rate) / 10;
}

/** A 0-1 rate as display text, always one decimal: 0.6 -> "60.0%". */
export function formatPct(rate: number): string {
  return `${toPct(rate).toFixed(1)}%`;
}

/**
 * B minus A in percentage points, taken from the rounded values toPct() shows,
 * so the three numbers on screen always add up. From the raw rates, 19/30 vs
 * 20/30 reads 63.3 / 66.7 / +3.3; this gives +3.4.
 */
export function pctDelta(a: number, b: number): number {
  return (tenths(b) - tenths(a)) / 10;
}

/**
 * A signed number with a true minus sign, so +3.4 and −3.4 line up in
 * tabular figures: 3.4 -> "+3.4", -0.125 -> "−0.13" (digits=2), 0 -> "0.0".
 */
export function formatSigned(value: number, digits = 1): string {
  const text = Math.abs(value).toFixed(digits);
  if (Number(text) === 0) return text;
  return `${value > 0 ? "+" : "−"}${text}`;
}

/** A p-value as people write it: "p < 0.001" or "p = 0.042". */
export function formatP(p: number): string {
  return p < 0.001 ? "p < 0.001" : `p = ${p.toFixed(3)}`;
}

const SHORT_DATE_TIME_FMT = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

/** Day, month and time, short enough for a picker: "2 Dec, 14:05". */
export function formatShortDateTime(iso: string): string {
  try {
    return SHORT_DATE_TIME_FMT.format(new Date(iso));
  } catch {
    return iso;
  }
}

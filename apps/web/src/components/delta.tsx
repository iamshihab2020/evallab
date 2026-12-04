import { formatSigned } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Which way a change went. Every delta in the app is coloured from this, so
 * "better" is always the accent and "worse" always red, on every page.
 */
export type Direction = "better" | "worse" | "same";

export function direction(value: number, higherIsBetter = true): Direction {
  if (value === 0) return "same";
  return value > 0 === higherIsBetter ? "better" : "worse";
}

export const DIRECTION_TEXT: Record<Direction, string> = {
  better: "text-better",
  worse: "text-worse",
  same: "text-muted-foreground",
};

/** Solid fill for the changed segment of a bar. */
export const DIRECTION_FILL: Record<Direction, string> = {
  better: "bg-better/80",
  worse: "bg-worse/80",
  same: "bg-foreground/30",
};

/** Faint tint for a whole table row. */
export const DIRECTION_TINT: Record<Direction, string> = {
  better: "bg-better/[0.07]",
  worse: "bg-worse/[0.07]",
  same: "",
};

const SPOKEN: Record<Direction, string> = {
  better: "better",
  worse: "worse",
  same: "no change",
};

/**
 * A signed change, coloured by direction. The sign carries the meaning too, so
 * the colour is never the only cue.
 */
export function Delta({
  value,
  digits = 1,
  unit,
  higherIsBetter = true,
  className,
}: {
  value: number | null;
  digits?: number;
  /** Shown after the number in a smaller, muted face, e.g. "pts". */
  unit?: string;
  higherIsBetter?: boolean;
  className?: string;
}) {
  if (value === null)
    return <span className="font-mono text-muted-foreground">—</span>;
  const dir = direction(value, higherIsBetter);
  const text = formatSigned(value, digits);
  return (
    <span
      className={cn("font-mono tabular-nums", DIRECTION_TEXT[dir], className)}
      title={`${text}${unit ? ` ${unit}` : ""} (${SPOKEN[dir]})`}
    >
      {text}
      {unit && (
        <span className="ml-1 text-[0.6em] text-muted-foreground">{unit}</span>
      )}
    </span>
  );
}

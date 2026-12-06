import { Badge } from "@/components/ui/badge";
import { formatSigned } from "@/lib/format";
import type { SwapResult, SwapVerdict } from "@/lib/types";
import { cn } from "@/lib/utils";

const LABEL: Record<SwapVerdict, string> = {
  safe: "Safe to swap",
  not_safe: "Not safe",
  not_enough_data: "Not enough data",
};

const VARIANT: Record<SwapVerdict, "pass" | "destructive" | "default"> = {
  safe: "pass",
  not_safe: "destructive",
  not_enough_data: "default",
};

/** The swap's verdict as a badge, worded the same everywhere. */
export function SwapVerdictBadge({
  verdict,
  className,
}: {
  verdict: SwapVerdict;
  className?: string;
}) {
  return (
    <Badge variant={VARIANT[verdict]} className={className}>
      {LABEL[verdict]}
    </Badge>
  );
}

const pts = (value: number) => `${Math.abs(value).toFixed(1)}`;

/** "3.3 points lower" / "1.0 point higher" / "the same". */
function change(value: number): string {
  const rounded = Number(Math.abs(value).toFixed(1));
  if (rounded === 0) return "the same";
  const unit = rounded === 1 ? "point" : "points";
  return `${pts(value)} ${unit} ${value < 0 ? "lower" : "higher"}`;
}

function bound(value: number): string {
  const rounded = Number(Math.abs(value).toFixed(1));
  if (rounded === 0) return "no change";
  return `${pts(value)} points ${value < 0 ? "lower" : "higher"}`;
}

/** The verdict in plain sentences, numbers included. */
export function verdictSentence(
  result: SwapResult,
  tolerancePp: number,
): string {
  if (result.reason === "too_few_cases") {
    return `Not enough data. Only ${result.paired_cases} cases were scored in both runs; at least 10 are needed.`;
  }
  const diff = `The candidate's pass rate is ${change(result.difference_pp)}`;
  const low = result.ci_low_pp ?? 0;
  const high = result.ci_high_pp ?? 0;
  const tol = `your tolerance of ${tolerancePp} points`;
  switch (result.verdict) {
    case "safe":
      return `Safe to swap. ${diff}. Even at worst it is ${bound(low)}, inside ${tol}.`;
    case "not_safe":
      return `Not safe. ${diff}. Even at best it is ${bound(high)}, beyond ${tol}.`;
    default:
      return `Not enough data. ${diff}, but the true difference could be anywhere from ${bound(low)} to ${bound(high)}. That range crosses ${tol}, so more cases are needed to decide.`;
  }
}

/**
 * The difference and its interval on one axis, with zero and the tolerance
 * line marked. The verdict reads straight off it: an interval wholly right of
 * the tolerance line is safe, wholly left is not safe.
 */
export function IntervalBar({
  result,
  tolerancePp,
}: {
  result: SwapResult;
  tolerancePp: number;
}) {
  const low = result.ci_low_pp;
  const high = result.ci_high_pp;
  if (low === null || high === null) return null;

  const left = Math.min(-tolerancePp, low) - 3;
  const right = Math.max(0, high) + 3;
  const span = right - left;
  const x = (v: number) => ((v - left) / span) * 100;

  return (
    <figure className="space-y-2">
      <div
        className="relative h-14"
        role="img"
        aria-label={`Difference ${formatSigned(result.difference_pp)} points, interval ${formatSigned(low)} to ${formatSigned(high)}, tolerance −${tolerancePp}.`}
      >
        {/* axis */}
        <div className="absolute inset-x-0 top-7 h-px bg-border" />
        {/* not-safe zone, left of the tolerance line */}
        <div
          className="absolute top-3 bottom-3 rounded-l bg-destructive/[0.06]"
          style={{ left: 0, width: `${x(-tolerancePp)}%` }}
        />
        {/* tolerance line */}
        <div
          className="absolute top-1 bottom-1 border-l border-dashed border-destructive/60"
          style={{ left: `${x(-tolerancePp)}%` }}
        />
        <span
          className="absolute -top-0.5 -translate-x-1/2 font-mono text-[10px] text-destructive"
          style={{ left: `${x(-tolerancePp)}%` }}
        >
          −{tolerancePp}
        </span>
        {/* zero */}
        <div
          className="absolute top-2 bottom-2 border-l border-muted-foreground/50"
          style={{ left: `${x(0)}%` }}
        />
        <span
          className="absolute bottom-[-2px] -translate-x-1/2 font-mono text-[10px] text-muted-foreground"
          style={{ left: `${x(0)}%` }}
        >
          0
        </span>
        {/* interval */}
        <div
          className={cn(
            "absolute top-[25px] h-1.5 rounded-full",
            result.verdict === "safe"
              ? "bg-accent"
              : result.verdict === "not_safe"
                ? "bg-destructive"
                : "bg-muted-foreground/60",
          )}
          style={{
            left: `${x(low)}%`,
            width: `${Math.max(0.5, x(high) - x(low))}%`,
          }}
        />
        {/* point estimate */}
        <div
          className="absolute top-[22px] h-3 w-3 -translate-x-1/2 rounded-full border-2 border-background bg-foreground"
          style={{ left: `${x(result.difference_pp)}%` }}
        />
      </div>
      <figcaption className="flex justify-between font-mono text-[11px] text-muted-foreground tabular-nums">
        <span>{formatSigned(low)}</span>
        <span>
          {formatSigned(result.difference_pp)} points ·{" "}
          {Math.round(result.ci_level * 100)}% interval
        </span>
        <span>{formatSigned(high)}</span>
      </figcaption>
    </figure>
  );
}

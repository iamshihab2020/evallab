import { formatPct } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * A pass rate, always to one decimal in tabular figures. When the counts are
 * known they go in the tooltip, so "63.3%" can be read as "19 of 30".
 */
export function PassRate({
  rate,
  passed,
  scored,
  className,
}: {
  rate: number | null;
  passed?: number;
  scored?: number;
  className?: string;
}) {
  if (rate === null)
    return (
      <span className={cn("font-mono text-muted-foreground", className)}>
        —
      </span>
    );
  const detail =
    passed !== undefined && scored !== undefined
      ? `${passed} of ${scored} scored cases passed`
      : undefined;
  return (
    <span className={cn("font-mono tabular-nums", className)} title={detail}>
      {formatPct(rate)}
    </span>
  );
}

/** A thin 0-100% bar for a pass rate, decorative next to the number. */
export function PassRateBar({
  rate,
  className,
}: {
  rate: number;
  className?: string;
}) {
  return (
    <div
      aria-hidden
      className={cn(
        "h-1.5 flex-1 overflow-hidden rounded-full bg-secondary",
        className,
      )}
    >
      <div
        className="h-full rounded-full bg-foreground"
        style={{ width: `${Math.min(1, Math.max(0, rate)) * 100}%` }}
      />
    </div>
  );
}

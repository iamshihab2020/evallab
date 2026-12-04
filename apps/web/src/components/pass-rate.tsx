"use client";

import { spring, useTempoTransition } from "@animate-ui/react/utils/motion";
import { motion } from "motion/react";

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

/**
 * A thin 0-100% bar for a pass rate, decorative next to the number. The fill
 * slides in to its value the first time it is seen: a full-width bar moved
 * behind a clip, so nothing is resized and its rounded end keeps its shape.
 */
export function PassRateBar({
  rate,
  className,
}: {
  rate: number;
  className?: string;
}) {
  const grow = useTempoTransition(spring.number);
  const hidden = (1 - Math.min(1, Math.max(0, rate))) * 100;
  return (
    <div
      aria-hidden
      className={cn(
        "h-1.5 flex-1 overflow-hidden rounded-full bg-secondary",
        className,
      )}
    >
      <motion.div
        className="h-full rounded-full bg-foreground"
        initial={{ x: "-100%" }}
        whileInView={{ x: `-${hidden}%` }}
        viewport={{ once: true }}
        transition={grow}
      />
    </div>
  );
}

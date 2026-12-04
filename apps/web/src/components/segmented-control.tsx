"use client";

import {
  ReducedMotionConfig,
  spring,
  useTempoTransition,
} from "@animate-ui/react/utils/motion";
import { motion } from "motion/react";
import { useId } from "react";

import { cn } from "@/lib/utils";

/**
 * A choice between a few views of the same thing. One surface marks the
 * selected option and glides to the next, so the selection is seen moving
 * rather than blinking from one button to another.
 */
export function SegmentedControl<T extends string>({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: string }[];
  /** What the control chooses, for screen readers. */
  label: string;
  className?: string;
}) {
  const id = useId();
  const glide = useTempoTransition(spring.selection);
  return (
    <ReducedMotionConfig>
      <div
        role="group"
        aria-label={label}
        className={cn(
          "inline-flex rounded-md border border-border bg-card p-0.5",
          className,
        )}
      >
        {options.map((o) => {
          const active = o.value === value;
          return (
            <button
              key={o.value}
              type="button"
              aria-pressed={active}
              onClick={() => onChange(o.value)}
              className={cn(
                "relative rounded-[5px] px-3 py-1 text-xs font-medium transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                active
                  ? "text-foreground"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {active && (
                <motion.span
                  layoutId={`segment-${id}`}
                  aria-hidden
                  transition={glide}
                  className="absolute inset-0 rounded-[5px] bg-secondary"
                />
              )}
              <span className="relative z-10">{o.label}</span>
            </button>
          );
        })}
      </div>
    </ReducedMotionConfig>
  );
}

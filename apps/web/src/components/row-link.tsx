"use client";

import { ArrowRight } from "lucide-react";
import {
  ReducedMotionConfig,
  scale,
  spring,
  useShouldReduceMotion,
  useTempoTransition,
} from "@animate-ui/react/utils/motion";
import { motion } from "motion/react";
import Link from "next/link";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

const MotionLink = motion.create(Link);

/** The bordered list that holds `RowLink`s on every index page. */
export function RowList({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <ReducedMotionConfig>
      <ul
        className={cn(
          "fade-up divide-y divide-border overflow-hidden rounded-lg border border-border bg-card",
          className,
        )}
      >
        {children}
      </ul>
    </ReducedMotionConfig>
  );
}

/**
 * One row of an index page: a real link (so it can be opened in a new tab and
 * reached by keyboard) that answers a press by scaling a hair, as a large
 * pressable surface should, and a hover by changing its background.
 */
export function RowLink({
  href,
  children,
  className,
}: {
  href: string;
  children: ReactNode;
  className?: string;
}) {
  const reduce = useShouldReduceMotion();
  const press = useTempoTransition(spring.press);
  return (
    <li>
      <MotionLink
        href={href}
        initial={{ transform: "scale(1)" }}
        whileTap={{
          transform: reduce ? "scale(1)" : `scale(${scale.choice})`,
        }}
        transition={press}
        className={cn(
          "group flex w-full items-center gap-6 px-5 py-4 text-left transition-colors duration-200 hover:bg-secondary/50 focus-visible:bg-secondary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
          className,
        )}
      >
        {children}
        <ArrowRight
          aria-hidden
          className="h-4 w-4 shrink-0 text-muted-foreground transition-[color,translate] duration-200 group-hover:text-foreground motion-safe:group-hover:translate-x-0.5"
        />
      </MotionLink>
    </li>
  );
}

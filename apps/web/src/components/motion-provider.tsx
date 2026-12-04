"use client";

import { MotionConfig } from "motion/react";

/**
 * Every motion/react animation follows the OS "reduce motion" setting: with it
 * on, transforms are dropped and only opacity fades remain.
 */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}

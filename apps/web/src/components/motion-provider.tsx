"use client";

import { AnimateUIProvider } from "@animate-ui/react/provider";
import { MotionConfig } from "motion/react";

/**
 * One place for the app's motion settings. Every animation follows the OS
 * "reduce motion" setting: with it on, transforms are dropped and only fades
 * remain. `tempo` paces every Animate UI token at once (1 is the default).
 */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return (
    <MotionConfig reducedMotion="user">
      <AnimateUIProvider tempo={1}>{children}</AnimateUIProvider>
    </MotionConfig>
  );
}

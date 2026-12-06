"use client";

import {
  blur,
  ReducedMotionConfig,
  transition,
  useTempoTransition,
} from "@animate-ui/react/utils/motion";
import { Loader2 } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type State = "pending" | "ok" | "slow" | "failed";

const SHOW_BANNER_AFTER_MS = 3_000;
const FAILED_AFTER_MS = 90_000;

export function WakeUpBanner() {
  const [state, setState] = useState<State>("pending");
  // Bumped by "Try again" to re-run the health check.
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;

    const slowTimer = setTimeout(() => {
      if (!cancelled) {
        setState((prev) => (prev === "pending" ? "slow" : prev));
      }
    }, SHOW_BANNER_AFTER_MS);

    const failTimer = setTimeout(() => {
      if (!cancelled) {
        setState((prev) => (prev === "ok" ? prev : "failed"));
      }
    }, FAILED_AFTER_MS);

    api("/api/v1/health")
      .then(() => {
        if (!cancelled) setState("ok");
      })
      .catch(() => {
        if (!cancelled) setState("failed");
      });

    return () => {
      cancelled = true;
      clearTimeout(slowTimer);
      clearTimeout(failTimer);
    };
  }, [attempt]);

  const unfold = useTempoTransition(transition.disclosure);
  const shown = state === "slow" || state === "failed";
  const isFail = state === "failed";

  // In normal flow above the sticky nav, so it pushes the page down instead of
  // covering the logo and links. It unfolds to make that room and folds away
  // once the API answers, so the page never jumps.
  return (
    <ReducedMotionConfig>
      <AnimatePresence initial={false}>
        {shown && (
          <motion.div
            key="banner"
            role="status"
            aria-live="polite"
            initial={{ height: 0, opacity: 0, filter: blur.disclosure }}
            animate={{ height: "auto", opacity: 1, filter: "blur(0px)" }}
            exit={{ height: 0, opacity: 0, filter: blur.disclosure }}
            transition={unfold}
            className="overflow-hidden print:hidden"
          >
            <div
              className={`border-b transition-colors duration-200 ${
                isFail
                  ? "border-destructive/40 bg-destructive/[0.08] text-destructive"
                  : "border-border bg-secondary text-foreground"
              }`}
            >
              <div className="container mx-auto flex min-h-9 items-center gap-3 px-6 py-1.5 text-xs sm:px-10 lg:px-16">
                {state === "slow" ? (
                  <p className="flex items-center gap-2">
                    <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
                    <span className="text-muted-foreground">
                      Waking the API. The free hosting tier sleeps when idle and
                      takes 30–60 s to start.
                    </span>
                  </p>
                ) : (
                  <>
                    <p>
                      The API isn&apos;t responding yet. It may still be
                      starting up.
                    </p>
                    <Button
                      variant="outline"
                      size="sm"
                      className="ml-auto h-7"
                      onClick={() => {
                        setState("pending");
                        setAttempt((n) => n + 1);
                      }}
                    >
                      Try again
                    </Button>
                  </>
                )}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </ReducedMotionConfig>
  );
}

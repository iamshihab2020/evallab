"use client";

import { AutoHeight } from "@animate-ui/react/primitives/effects/auto-height";
import {
  blur,
  shift,
  transition,
  useTempoTransition,
} from "@animate-ui/react/utils/motion";
import { AnimatePresence, motion } from "motion/react";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";

const KEY = "evallab.tour.completed";

const STEPS = [
  {
    title: "Welcome to EvalLab",
    body: "EvalLab scores LLM agents with an LLM judge, then checks the judge against people. Five steps, each one unlocks the next.",
  },
  {
    title: "Test set",
    body: "A list of inputs your agent should handle, each with the behaviour you expect. Write your own, or load a seeded one.",
  },
  {
    title: "Agent",
    body: "A prompt and a model: the thing being scored. Editing an agent saves a new version, so old runs stay reproducible.",
  },
  {
    title: "Run",
    body: "Score one agent on one test set. A judge model scores each answer 1–5 against the expected behaviour; 4 or more passes.",
  },
  {
    title: "Compare",
    body: "Put two runs side by side. A sign test on the cases that flipped between pass and fail says whether the difference is likely real.",
  },
  {
    title: "Study",
    body: "Score outputs yourself in blind mode, re-score them with other judges, and see how far each judge agrees with you.",
  },
];

function markSeen() {
  try {
    localStorage.setItem(KEY, "true");
  } catch {
    // Storage blocked: the tour may show again, nothing worse.
  }
}

/**
 * The first-visit walkthrough. Built on the Radix dialog, so focus is trapped
 * inside, Escape closes it and the title and body are announced. However it is
 * closed (Skip, Escape, a click outside, or the last step) it counts as seen.
 */
export function Tour() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [step, setStepRaw] = useState(0);
  // +1 when the reader went forward, -1 when they went back: the steps slide
  // the way they are walked.
  const [direction, setDirection] = useState(1);
  const stepIn = useTempoTransition(transition.panelIn);
  const stepOut = useTempoTransition(transition.panelOut);

  function setStep(next: number | ((s: number) => number)) {
    const value = typeof next === "function" ? next(step) : next;
    setDirection(value >= step ? 1 : -1);
    setStepRaw(value);
  }

  useEffect(() => {
    const onOpen = () => {
      setStepRaw(0);
      setDirection(1);
      setOpen(true);
    };
    window.addEventListener("evallab:tour-open", onOpen);
    return () => window.removeEventListener("evallab:tour-open", onOpen);
  }, []);

  useEffect(() => {
    // Not over the landing page: a first-time reader there should see the
    // study, not a modal. Inside the app it opens once.
    if (pathname === "/") return;
    let seen = true;
    try {
      seen = localStorage.getItem(KEY) !== null;
    } catch {}
    if (seen) return;
    // Deferred so the open isn't a synchronous setState inside the effect.
    const id = window.setTimeout(() => {
      setStepRaw(0);
      setDirection(1);
      setOpen(true);
    }, 0);
    return () => window.clearTimeout(id);
  }, [pathname]);

  function onOpenChange(next: boolean) {
    setOpen(next);
    if (!next) markSeen();
  }

  const current = STEPS[step];
  const isLast = step === STEPS.length - 1;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        className="gap-5 p-6 sm:max-w-md"
        aria-describedby="tour-body"
      >
        <div className="flex items-center justify-between">
          <span className="text-xs tabular-nums text-muted-foreground">
            {step + 1} of {STEPS.length}
          </span>
          <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
            Skip
          </Button>
        </div>
        {/* One step leaves toward where it came from and the next comes in
            from where the reader is going, while the dialog's height follows
            the text. Going back mirrors it. */}
        <AutoHeight deps={[step]}>
          <AnimatePresence mode="wait" initial={false} custom={direction}>
            <motion.div
              key={step}
              custom={direction}
              variants={{
                enter: (d: number) => ({
                  opacity: 0,
                  x: d * shift.step,
                  filter: blur.panel,
                }),
                shown: {
                  opacity: 1,
                  x: 0,
                  filter: "blur(0px)",
                  transition: stepIn,
                },
                leave: (d: number) => ({
                  opacity: 0,
                  x: -d * shift.step,
                  filter: blur.panel,
                  transition: stepOut,
                }),
              }}
              initial="enter"
              animate="shown"
              exit="leave"
              className="space-y-2"
              aria-live="polite"
            >
              <DialogTitle className="font-display text-xl">
                {current.title}
              </DialogTitle>
              <DialogDescription
                id="tour-body"
                className="text-sm leading-relaxed text-muted-foreground"
              >
                {current.body}
              </DialogDescription>
            </motion.div>
          </AnimatePresence>
        </AutoHeight>
        <div aria-hidden className="flex items-center gap-1">
          {STEPS.map((_, i) => (
            <span
              key={i}
              className={`h-0.5 flex-1 rounded-full transition-colors duration-300 ${
                i <= step ? "bg-foreground" : "bg-border"
              }`}
            />
          ))}
        </div>
        <div className="flex items-center justify-between">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            disabled={step === 0}
          >
            Back
          </Button>
          <Button
            variant="primary"
            size="sm"
            // Focus lands here first, so Enter walks through the tour.
            autoFocus
            onClick={() => {
              if (isLast) onOpenChange(false);
              else setStep((s) => s + 1);
            }}
          >
            {isLast ? "Done" : "Next"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

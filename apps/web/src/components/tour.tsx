"use client";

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
    title: "Step 1 · Test set",
    body: "A list of inputs your agent should handle, each with the behaviour you expect. Write your own, or load a seeded one.",
  },
  {
    title: "Step 2 · Agent",
    body: "A prompt and a model: the thing being scored. Editing an agent saves a new version, so old runs stay reproducible.",
  },
  {
    title: "Step 3 · Run",
    body: "Score one agent on one test set. A judge model scores each answer 1–5 against the expected behaviour; 4 or more passes.",
  },
  {
    title: "Step 4 · Compare",
    body: "Put two runs side by side. A sign test on the cases that flipped between pass and fail says whether the difference is likely real.",
  },
  {
    title: "Step 5 · Study",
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
  const [step, setStep] = useState(0);

  useEffect(() => {
    const onOpen = () => {
      setStep(0);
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
      setStep(0);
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
          <span
            className="font-mono text-xs text-muted-foreground"
            aria-label={`Step ${step + 1} of ${STEPS.length}`}
          >
            {String(step + 1).padStart(2, "0")} /{" "}
            {String(STEPS.length).padStart(2, "0")}
          </span>
          <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
            Skip
          </Button>
        </div>
        <div className="space-y-2" aria-live="polite">
          <DialogTitle className="text-xl font-medium tracking-tight">
            {current.title}
          </DialogTitle>
          <DialogDescription
            id="tour-body"
            className="text-sm leading-relaxed text-muted-foreground"
          >
            {current.body}
          </DialogDescription>
        </div>
        <div aria-hidden className="flex items-center gap-1">
          {STEPS.map((_, i) => (
            <span
              key={i}
              className={`h-0.5 flex-1 rounded-full transition-colors ${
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
            {isLast ? "Start building" : "Next"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

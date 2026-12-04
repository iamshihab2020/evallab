"use client";

import { Minus, Plus } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Verdict, verdictOf } from "@/components/verdict";
import { cn } from "@/lib/utils";

const CASES = 30;
const BOTH_FAIL = 4;
const MAX_FLIPS = 10;

// A fixed shuffle of the 30 cases, so the flipped ones are scattered across
// the strip like real results instead of sitting in a block at the left.
const ORDER = [
  17, 4, 26, 11, 0, 22, 8, 29, 14, 2, 20, 6, 25, 12, 18, 1, 27, 9, 23, 5, 15,
  28, 3, 19, 10, 24, 7, 21, 13, 16,
];

type Outcome = "both-pass" | "both-fail" | "only-b" | "only-a";

function outcomeOf(rank: number, onlyB: number, onlyA: number): Outcome {
  if (rank < onlyB) return "only-b";
  if (rank < onlyB + onlyA) return "only-a";
  if (rank >= CASES - BOTH_FAIL) return "both-fail";
  return "both-pass";
}

function choose(n: number, k: number): number {
  let c = 1;
  for (let i = 0; i < k; i++) c = (c * (n - i)) / (i + 1);
  return c;
}

/** Two-sided exact sign test: how likely a split this lopsided is by chance. */
function signTestP(onlyB: number, onlyA: number): number | null {
  const n = onlyB + onlyA;
  if (n === 0) return null;
  const k = Math.min(onlyB, onlyA);
  let tail = 0;
  for (let i = 0; i <= k; i++) tail += choose(n, i);
  return Math.min(1, (2 * tail) / 2 ** n);
}

/**
 * The idea the app is built on, as something to try: two prompts on the same
 * 30 cases. Only the cases that changed between pass and fail carry
 * information, and an exact sign test on them says whether the gap could be
 * chance. The numbers here are an illustration, not a stored run.
 */
export function SignTestDemo() {
  const [onlyB, setOnlyB] = useState(5);
  const [onlyA, setOnlyA] = useState(2);

  const p = signTestP(onlyB, onlyA);
  const net = onlyB - onlyA;
  const passedA = CASES - BOTH_FAIL - onlyB;
  const passedB = CASES - BOTH_FAIL - onlyA;

  const summary =
    p === null
      ? "No case changed, so there is nothing to test."
      : `${onlyB + onlyA} cases changed. A split of ${onlyB} to ${onlyA} happens by chance ${p < 0.001 ? "less than 0.1%" : `${(p * 100).toFixed(p < 0.1 ? 1 : 0)}%`} of the time.`;

  return (
    <figure className="rounded-xl border border-border bg-card">
      <figcaption className="border-b border-border px-5 py-4">
        <p className="text-sm font-medium">
          Prompt B passes {net === 0 ? "as many cases as" : null}
          {net !== 0 && (
            <>
              <span className="font-mono tabular-nums">{Math.abs(net)}</span>{" "}
              {net > 0 ? "more" : "fewer"} cases than
            </>
          )}{" "}
          prompt A. Is it {net < 0 ? "worse" : "better"}?
        </p>
        <p className="mt-1 text-xs text-muted-foreground">
          An illustration with 30 cases. Change how many flipped each way.
        </p>
      </figcaption>

      <div className="space-y-4 px-5 py-5">
        <Strip label="A" passed={passedA}>
          {ORDER.map((rank, i) => {
            const o = outcomeOf(rank, onlyB, onlyA);
            return (
              <Cell
                key={i}
                pass={o === "both-pass" || o === "only-a"}
                tone={o === "only-a" ? "worse" : null}
              />
            );
          })}
        </Strip>
        <Strip label="B" passed={passedB}>
          {ORDER.map((rank, i) => {
            const o = outcomeOf(rank, onlyB, onlyA);
            return (
              <Cell
                key={i}
                pass={o === "both-pass" || o === "only-b"}
                tone={o === "only-b" ? "better" : null}
              />
            );
          })}
        </Strip>
      </div>

      <div className="grid grid-cols-2 gap-px border-y border-border bg-border">
        <Stepper
          label="Only B passed"
          swatch="bg-better"
          value={onlyB}
          onChange={setOnlyB}
        />
        <Stepper
          label="Only A passed"
          swatch="bg-worse"
          value={onlyA}
          onChange={setOnlyA}
        />
      </div>

      <div
        aria-live="polite"
        className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 py-4"
      >
        <div className="space-y-1">
          <p className="flex items-baseline gap-2">
            <span className="text-xs text-muted-foreground">
              Exact sign test
            </span>
            <span className="font-mono text-xl tabular-nums">
              {p === null ? "—" : `p = ${p < 0.001 ? "<0.001" : p.toFixed(3)}`}
            </span>
          </p>
          <p className="max-w-[34ch] text-xs leading-relaxed text-muted-foreground">
            {summary}
          </p>
        </div>
        <Verdict verdict={p === null ? "no_flips" : verdictOf(p)} />
      </div>
    </figure>
  );
}

function Strip({
  label,
  passed,
  children,
}: {
  label: string;
  passed: number;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-start gap-3">
      <span className="w-3 text-xs font-medium text-muted-foreground">
        {label}
      </span>
      <div
        role="img"
        aria-label={`Prompt ${label}: ${passed} of ${CASES} cases passed`}
        className="grid flex-1 grid-cols-[repeat(15,minmax(0,1fr))] gap-1"
      >
        {children}
      </div>
      <span className="w-12 text-right font-mono text-xs tabular-nums text-muted-foreground">
        {passed}/{CASES}
      </span>
    </div>
  );
}

/** One case: filled when it passed, an outline when it failed. */
function Cell({
  pass,
  tone,
}: {
  pass: boolean;
  tone: "better" | "worse" | null;
}) {
  return (
    <span
      className={cn(
        "aspect-square rounded-[3px] border transition-colors duration-200",
        pass
          ? tone === "better"
            ? "border-better bg-better"
            : tone === "worse"
              ? "border-worse bg-worse"
              : "border-foreground/25 bg-foreground/25"
          : "border-foreground/25 bg-transparent",
      )}
    />
  );
}

function Stepper({
  label,
  swatch,
  value,
  onChange,
}: {
  label: string;
  swatch: string;
  value: number;
  onChange: (next: number) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-3 bg-card px-5 py-3">
      <span className="flex items-center gap-2 text-xs text-muted-foreground">
        <span aria-hidden className={cn("h-2 w-2 rounded-[2px]", swatch)} />
        {label}
      </span>
      <span className="flex items-center gap-1.5">
        <Button
          type="button"
          variant="outline"
          size="icon-sm"
          aria-label={`Fewer cases where ${label.toLowerCase()}`}
          disabled={value === 0}
          onClick={() => onChange(value - 1)}
        >
          <Minus aria-hidden className="h-3.5 w-3.5" />
        </Button>
        <span className="w-6 text-center font-mono text-sm tabular-nums">
          {value}
        </span>
        <Button
          type="button"
          variant="outline"
          size="icon-sm"
          aria-label={`More cases where ${label.toLowerCase()}`}
          disabled={value === MAX_FLIPS}
          onClick={() => onChange(value + 1)}
        >
          <Plus aria-hidden className="h-3.5 w-3.5" />
        </Button>
      </span>
    </div>
  );
}

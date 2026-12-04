import { Badge } from "@/components/ui/badge";
import type { PassFlipTest } from "@/lib/types";

/**
 * "tie" is for the study tables: both agents pass the same share of cases, so
 * there is no gap to test. It is not the same as p = 1, which a single flipped
 * case also gives.
 */
export type VerdictKind = PassFlipTest["verdict"] | "tie";

const VERDICT: Record<
  VerdictKind,
  { label: string; variant: "outline" | "default"; title: string }
> = {
  likely_real: {
    label: "Likely real",
    variant: "outline",
    title:
      "The exact sign test on pass/fail flips is below α: unlikely to be noise.",
  },
  inconclusive: {
    label: "Inconclusive",
    variant: "default",
    title: "The flips could be noise at this sample size.",
  },
  no_flips: {
    label: "No flips",
    variant: "default",
    title: "No case changed between pass and fail.",
  },
  tie: {
    label: "No difference",
    variant: "default",
    title:
      "Both agents pass the same share of these cases, so there is no gap to test.",
  },
};

/** The sign-test verdict for a pass-rate difference, worded the same everywhere. */
export function Verdict({ verdict }: { verdict: VerdictKind }) {
  const v = VERDICT[verdict];
  return (
    <Badge variant={v.variant} title={v.title}>
      {v.label}
    </Badge>
  );
}

/** The verdict for a bare p-value (study tables carry no flip counts). */
export function verdictOf(p: number, tie = false, alpha = 0.05): VerdictKind {
  if (tie) return "tie";
  return p < alpha ? "likely_real" : "inconclusive";
}

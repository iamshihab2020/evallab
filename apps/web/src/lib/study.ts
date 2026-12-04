// Reads a judge study's results the way docs/judge-study/PROTOCOL.md states its
// hypotheses, so the study page and the landing page say the same thing.

import type {
  StudyDetail,
  StudyKappaDifference,
  StudyRaterSummary,
} from "@/lib/types";

export const PROTOCOL_URL =
  "https://github.com/iamshihab2020/evallab/blob/main/docs/judge-study/PROTOCOL.md";

/** The study's write-up, built from its exported results (docs/report/). */
export const REPORT_URL =
  "https://github.com/iamshihab2020/evallab/blob/main/docs/report/report.pdf";

/** The protocol's ±0.10 equivalence margin, mirrored from services/study.py. */
export const EQUIVALENCE_MARGIN = 0.1;

export type StudyRoles = {
  large: StudyRaterSummary | null;
  small: StudyRaterSummary | null;
  repeat: StudyRaterSummary | null;
  human: StudyRaterSummary | null;
};

/**
 * Who is who. The baseline judge is the large one; a judge on another model is
 * the small one; a second judge on the baseline's model is the repeat.
 */
export function studyRoles(study: StudyDetail): StudyRoles {
  const { raters } = study.results;
  const base = study.baseline_judge_model;
  const judges = raters.filter((r) => r.kind === "judge");
  return {
    large: judges.find((r) => r.key === base) ?? null,
    small: judges.find((r) => r.model !== base) ?? null,
    repeat: judges.find((r) => r.model === base && r.key !== base) ?? null,
    human: raters.find((r) => r.kind === "human") ?? null,
  };
}

/** Which way the interval points, in the protocol's own first-minus-second order. */
export type Reading = "equivalent" | "first" | "second" | "unclear";

export type OrientedDifference = {
  n: number;
  difference: number | null;
  ciLow: number | null;
  ciHigh: number | null;
  /** null until there are enough outputs scored by all three raters. */
  reading: Reading | null;
};

/**
 * κ(first, reference) − κ(second, reference), whichever order the API
 * computed it in. Flipping the order negates the difference and its interval.
 */
export function orientedDifference(
  differences: StudyKappaDifference[],
  first: string,
  second: string,
  reference: string,
): OrientedDifference | null {
  for (const d of differences) {
    if (d.reference !== reference) continue;
    const same = d.rater_a === first && d.rater_b === second;
    const flipped = d.rater_a === second && d.rater_b === first;
    if (!same && !flipped) continue;
    const neg = (v: number | null) => (v === null ? null : -v);
    const reading: Reading | null =
      d.reading === null
        ? null
        : d.reading === "equivalent" || d.reading === "unclear"
          ? d.reading
          : (d.reading === "a_higher") === same
            ? "first"
            : "second";
    return {
      n: d.n,
      difference: same ? d.difference : neg(d.difference),
      ciLow: same ? d.ci_low : neg(d.ci_high),
      ciHigh: same ? d.ci_high : neg(d.ci_low),
      reading,
    };
  }
  return null;
}

export type WinnerCheck = {
  testSetId: string;
  large: string | null | undefined;
  small: string | null | undefined;
  repeat: string | null | undefined;
  human: string | null | undefined;
  /** Large and small judges pick the same winner (a tie counts as a pick). */
  judgesAgree: boolean | null;
  /**
   * The large judge's second pass picks what its first did. When it doesn't,
   * a large-vs-small difference on that test set can't be put on the judge.
   */
  repeatAgrees: boolean | null;
};

/**
 * H3 per test set. `undefined` means that rater has no paired cases there yet;
 * `null` means a tie.
 */
export function winnerChecks(
  study: StudyDetail,
  roles: StudyRoles,
): WinnerCheck[] {
  return study.results.verdicts
    .filter((v) => v.agent_ids.length === 2)
    .map((v) => {
      const pick = (key: string | undefined) => {
        const rv = v.by_rater.find((r) => r.rater === key);
        return rv && rv.paired_cases > 0 ? rv.winner : undefined;
      };
      const large = pick(roles.large?.key);
      const small = pick(roles.small?.key);
      const repeat = pick(roles.repeat?.key);
      return {
        testSetId: v.test_set_id,
        large,
        small,
        repeat,
        human: pick(roles.human?.key),
        judgesAgree:
          large === undefined || small === undefined ? null : large === small,
        repeatAgrees:
          large === undefined || repeat === undefined ? null : large === repeat,
      };
    });
}

/**
 * The anchoring caveat, worded once for the study page and the finding. The
 * API counts any change of score or note after the first save, and in blind
 * mode the first save is what reveals the judge's score.
 */
export function editedScoresCaveat(n: number): string {
  return `${n} human ${n === 1 ? "score was" : "scores were"} changed (score or note) after the judge's score was shown`;
}

/** How many of the study's outputs the human has scored. */
export function labelProgress(study: StudyDetail): {
  scored: number;
  outputs: number;
} {
  return {
    scored: study.runs.reduce((s, r) => s + r.human_scored, 0),
    outputs: study.runs.reduce((s, r) => s + r.outputs, 0),
  };
}

import Link from "next/link";

import { formatPct } from "@/lib/format";
import {
  REPORT_URL,
  editedScoresCaveat,
  orientedDifference,
  studyRoles,
} from "@/lib/study";
import type { StudyDetail, StudyPairAgreement } from "@/lib/types";

function pairOf(
  agreement: StudyPairAgreement[],
  a: string,
  b: string,
): StudyPairAgreement | null {
  return (
    agreement.find(
      (p) =>
        (p.rater_a === a && p.rater_b === b) ||
        (p.rater_a === b && p.rater_b === a),
    ) ?? null
  );
}

function interval(p: StudyPairAgreement): string | null {
  if (p.ci_low === null || p.ci_high === null) return null;
  return `95% CI [${p.ci_low.toFixed(2)}, ${p.ci_high.toFixed(2)}]`;
}

/**
 * The study's headline once every output has a human score: how far each judge
 * agrees with the human, and how lenient the judges are next to the human. The
 * sentence follows the pre-specified rule for H1; the write-up does the rest.
 */
export function StudyFinding({ study }: { study: StudyDetail }) {
  const { large, small, human } = studyRoles(study);
  if (!large || !small || !human) return null;
  const { agreement, kappa_differences, raters } = study.results;
  const largeHuman = pairOf(agreement, large.key, human.key);
  const smallHuman = pairOf(agreement, small.key, human.key);
  const judgePair = pairOf(agreement, large.key, small.key);
  const h1 = orientedDifference(
    kappa_differences,
    small.key,
    large.key,
    human.key,
  );
  if (
    largeHuman?.weighted_kappa == null ||
    smallHuman?.weighted_kappa == null ||
    !h1?.reading
  )
    return null;

  const headline = {
    second: `${large.label} agreed with the human more closely than ${small.label}.`,
    first: `${small.label} agreed with the human more closely than ${large.label}.`,
    equivalent: `${small.label} agreed with the human about as well as ${large.label}.`,
    unclear: `The data can't tell whether ${small.label} or ${large.label} agrees with the human more.`,
  }[h1.reading];
  // Said only when the intervals don't overlap: the small judge's agreement
  // with the large one is then clearly above its agreement with the human.
  const judgesCloser =
    judgePair?.weighted_kappa != null &&
    judgePair.ci_low !== null &&
    smallHuman.ci_high !== null &&
    judgePair.ci_low > smallHuman.ci_high;

  const judgeRates = raters
    .filter((r) => r.kind === "judge" && r.pass_rate !== null)
    .map((r) => r.pass_rate!);
  const low = Math.min(...judgeRates);
  const high = Math.max(...judgeRates);
  const judgeRange =
    formatPct(low) === formatPct(high)
      ? formatPct(low)
      : `${formatPct(low).replace("%", "")}–${formatPct(high)}`;

  const tiles = [
    {
      label: `Weighted κ, ${large.label} vs human`,
      value: largeHuman.weighted_kappa.toFixed(2),
      note: interval(largeHuman),
    },
    {
      label: `Weighted κ, ${small.label} vs human`,
      value: smallHuman.weighted_kappa.toFixed(2),
      note: interval(smallHuman),
    },
    {
      label: "Outputs passed",
      value:
        human.pass_rate === null ? "—" : `${formatPct(human.pass_rate)} human`,
      note: judgeRates.length > 0 ? `${judgeRange} by the judges` : null,
    },
  ];

  return (
    <section aria-labelledby="finding-title" className="space-y-4">
      <h2 id="finding-title" className="eyebrow">
        Finding
      </h2>
      <p className="max-w-3xl text-base leading-relaxed">
        {headline}
        {judgesCloser &&
          ` ${small.label} agrees with ${large.label} (κ ${judgePair!.weighted_kappa!.toFixed(2)}) far more closely than with the human (κ ${smallHuman.weighted_kappa.toFixed(2)}), with intervals that don't overlap: here, agreement between judges overstated how well the cheaper one stands in for a person.`}
      </p>
      <dl className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-3">
        {tiles.map((t) => (
          <div key={t.label} className="space-y-1 bg-card px-5 py-4">
            <dt className="text-xs text-muted-foreground">{t.label}</dt>
            <dd className="font-mono text-2xl tabular-nums">{t.value}</dd>
            {t.note && (
              <dd className="font-mono text-xs tabular-nums text-muted-foreground">
                {t.note}
              </dd>
            )}
          </div>
        ))}
      </dl>
      {study.human_scores_edited > 0 && (
        <p className="max-w-3xl text-sm text-muted-foreground">
          {`Caveat: ${editedScoresCaveat(study.human_scores_edited)}, which could pull them toward that judge. The `}
          <Link
            href={REPORT_URL}
            target="_blank"
            rel="noreferrer"
            className="underline underline-offset-4 hover:text-foreground"
          >
            technical report
            <span className="sr-only"> (opens in a new tab)</span>
          </Link>{" "}
          checks how much that matters.
        </p>
      )}
    </section>
  );
}

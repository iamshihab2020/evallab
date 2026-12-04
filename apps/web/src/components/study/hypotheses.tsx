import { ArrowUpRight } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { formatSigned } from "@/lib/format";
import {
  PROTOCOL_URL,
  labelProgress,
  orientedDifference,
  studyRoles,
  winnerChecks,
  type OrientedDifference,
  type Reading,
} from "@/lib/study";
import type { StudyDetail } from "@/lib/types";

type Status = { label: string; decided: boolean };

function interval(d: OrientedDifference): string {
  if (d.difference === null) return "—";
  const ci =
    d.ciLow !== null && d.ciHigh !== null
      ? ` [${formatSigned(d.ciLow, 2)}, ${formatSigned(d.ciHigh, 2)}]`
      : "";
  return `${formatSigned(d.difference, 2)}${ci}`;
}

function differenceStatus(
  d: OrientedDifference | null,
  words: Record<Reading, string>,
  waiting: string,
): Status {
  if (!d || d.reading === null) return { label: waiting, decided: false };
  return { label: words[d.reading], decided: d.reading !== "unclear" };
}

/**
 * The protocol's three hypotheses, each with its measured value and what the
 * pre-specified decision rule makes of it. Nothing here is interpreted beyond
 * the rule; the write-up does that.
 */
export function Hypotheses({ study }: { study: StudyDetail }) {
  const roles = studyRoles(study);
  const { scored, outputs } = labelProgress(study);
  const diffs = study.results.kappa_differences;
  const name = (r: { label: string } | null, fallback: string) =>
    r?.label ?? fallback;
  const large = name(roles.large, "large judge");
  const small = name(roles.small, "small judge");

  const h1 =
    roles.small && roles.large && roles.human
      ? orientedDifference(
          diffs,
          roles.small.key,
          roles.large.key,
          roles.human.key,
        )
      : null;
  const h2 =
    roles.small && roles.repeat && roles.large
      ? orientedDifference(
          diffs,
          roles.small.key,
          roles.repeat.key,
          roles.large.key,
        )
      : null;
  // H1 compares judges with the human, so until every output has a human
  // score its reading can still move: label it interim, never decided.
  const labelling = scored < outputs;
  const h1Status = differenceStatus(
    h1,
    {
      equivalent: "Equivalent (inside ±0.10)",
      first: `${small} closer to the human`,
      second: `${large} closer to the human`,
      unclear: "Can't tell: interval too wide",
    },
    `Waiting for human scores · ${scored} of ${outputs}`,
  );
  const h1Shown: Status =
    labelling && h1?.reading != null
      ? {
          label: `Interim, ${scored} of ${outputs} labelled · ${h1Status.label}`,
          decided: false,
        }
      : h1Status;
  const checks = winnerChecks(study, roles);
  const compared = checks.filter((c) => c.judgesAgree !== null);
  const same = compared.filter((c) => c.judgesAgree).length;
  const withHuman = checks.filter((c) => c.human !== undefined);
  // Where the large judge's own repeat changes the winner too, a large-vs-small
  // difference there is within the large judge's noise.
  const unstable = compared.filter(
    (c) => !c.judgesAgree && c.repeatAgrees === false,
  ).length;

  const rows: {
    tag: string;
    claim: string;
    measure: string;
    value: string;
    status: Status;
  }[] = [
    {
      tag: "H1",
      claim: `${small} agrees with the human about as well as ${large}.`,
      measure: `Δκ = κ(${small}, human) − κ(${large}, human)`,
      value: h1 ? `${interval(h1)} · n = ${h1.n}` : "—",
      status: h1Shown,
    },
    {
      tag: "H2",
      claim: `${small} agrees with ${large} about as well as ${large} agrees with itself.`,
      measure: `Δκ = κ(${small}, ${large}) − κ(${large} repeat, ${large})`,
      value: h2 ? `${interval(h2)} · n = ${h2.n}` : "—",
      status: differenceStatus(
        h2,
        {
          equivalent: "Equivalent (inside ±0.10)",
          first: `${small} closer than the repeat`,
          second: `Repeat closer: ${small} falls short`,
          unclear: "Can't tell: interval too wide",
        },
        "Waiting for the repeat run",
      ),
    },
    {
      tag: "H3",
      claim: "The winning prompt doesn't depend on the judge.",
      measure:
        "Winner by pass rate, per test set; exact sign test, uncorrected",
      value:
        compared.length === 0
          ? "—"
          : `Same winner on ${same} of ${compared.length} test sets` +
            (unstable > 0
              ? ` · where they differ, ${large} also disagrees with its own repeat (${unstable} of ${compared.length - same})`
              : "") +
            (withHuman.length > 0
              ? ` · human scored ${withHuman.length} of ${checks.length}`
              : ""),
      status:
        compared.length === 0
          ? { label: "Waiting for both judges", decided: false }
          : same === compared.length
            ? { label: "Same winner everywhere", decided: true }
            : {
                label: `Winner changes on ${compared.length - same} of ${compared.length}`,
                decided: true,
              },
    },
  ];

  return (
    <section aria-labelledby="hypotheses-title" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="hypotheses-title" className="eyebrow">
          Pre-specified hypotheses
        </h2>
        <Link
          href={PROTOCOL_URL}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
        >
          Read the protocol
          <ArrowUpRight aria-hidden className="h-3 w-3" />
          <span className="sr-only">(opens in a new tab)</span>
        </Link>
      </div>
      <ol className="grid gap-px overflow-hidden rounded-lg border border-border bg-border">
        {rows.map((r) => (
          <li
            key={r.tag}
            className="grid gap-3 bg-card px-5 py-4 sm:grid-cols-[2.5rem_1fr_auto] sm:items-start"
          >
            <span className="font-mono text-xs text-muted-foreground pt-0.5">
              {r.tag}
            </span>
            <div className="min-w-0 space-y-1">
              <p className="text-sm font-medium leading-snug">{r.claim}</p>
              <p className="text-xs text-muted-foreground">{r.measure}</p>
              <p className="font-mono text-xs tabular-nums">{r.value}</p>
            </div>
            <Badge
              variant={r.status.decided ? "outline" : "default"}
              className="justify-self-start sm:justify-self-end"
            >
              {r.status.label}
            </Badge>
          </li>
        ))}
      </ol>
    </section>
  );
}

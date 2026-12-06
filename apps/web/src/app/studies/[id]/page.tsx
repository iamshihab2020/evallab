"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/page-header";
import { DetailSkeleton } from "@/components/skeleton";
import { PassRate } from "@/components/pass-rate";
import { QueryError } from "@/components/query-error";
import { RunStatusBadge } from "@/components/run-label";
import { AgreementMatrix } from "@/components/study/agreement-matrix";
import { Hypotheses } from "@/components/study/hypotheses";
import { KappaForest } from "@/components/study/kappa-forest";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Verdict, verdictOf } from "@/components/verdict";
import { api } from "@/lib/api";
import { formatP, formatPct, formatSigned } from "@/lib/format";
import { editedScoresCaveat, labelProgress } from "@/lib/study";
import type {
  StudyDetail,
  StudyKappaDifference,
  StudyRunInfo,
  StudyTestSetVerdict,
} from "@/lib/types";

const rate = (v: number | null) => (v === null ? "—" : formatPct(v));
const num = (v: number | null, digits = 2) =>
  v === null ? "—" : v.toFixed(digits);
const signed = (v: number | null) => (v === null ? "—" : formatSigned(v, 2));

const isActive = (s: string) => s === "pending" || s === "running";

export default function StudyPage() {
  const { id } = useParams<{ id: string }>();
  const {
    data: study,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ["studies", id],
    queryFn: () => api<StudyDetail>(`/api/v1/studies/${id}`),
    // Runs in a study keep finishing in the background.
    refetchInterval: (q) =>
      q.state.data?.runs.some(
        (r) =>
          isActive(r.status) || r.rejudges.some((rj) => isActive(rj.status)),
      )
        ? 15_000
        : false,
  });

  if (isLoading) return <DetailSkeleton />;
  if (error || !study)
    return (
      <QueryError
        error={error ?? new Error("No data returned")}
        what="study"
        onRetry={() => refetch()}
      />
    );

  const { results } = study;
  const label = new Map(results.raters.map((r) => [r.key, r.label]));
  const agentName = new Map(study.runs.map((r) => [r.agent_id, r.agent_name]));
  const setName = new Map(
    study.runs.map((r) => [r.test_set_id, r.test_set_name]),
  );
  const { scored, outputs } = labelProgress(study);
  // While labelling is unfinished the Score links are the page's main job, so
  // the runs come first; once it's done they move below the results.
  const labelling = scored < outputs;
  const runs = <RunsCard study={study} scored={scored} outputs={outputs} />;
  // Test sets with a two-agent sign test: the number of uncorrected tests.
  const tested = results.verdicts.filter((v) => v.agent_ids.length >= 2);

  return (
    <div className="space-y-10">
      <PageHeader
        back={{ href: "/studies", label: "studies" }}
        eyebrow="Study"
        title={study.name}
        blurb={study.question ?? undefined}
      />

      <Hypotheses study={study} />

      {labelling && runs}

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-normal">
            Agreement between raters · {results.outputs} outputs
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          <p className="max-w-3xl text-sm text-muted-foreground">
            Weighted κ treats the 1–5 scale as ordered and corrects for chance:
            1 is perfect, 0 is chance. Intervals are a 95% bootstrap over
            outputs, shown from 10 shared outputs.
          </p>
          <div className="space-y-8">
            <AgreementMatrix
              raters={results.raters}
              agreement={results.agreement}
            />
            <KappaForest agreement={results.agreement} label={label} />
          </div>
          <AgreementTable study={study} label={label} />
        </CardContent>
      </Card>

      {results.kappa_differences.length > 0 && (
        <KappaDifferenceCard
          differences={results.kappa_differences}
          label={label}
        />
      )}

      <RatersCard study={study} />

      <section aria-labelledby="verdicts-title" className="space-y-4">
        <h2 id="verdicts-title" className="eyebrow">
          Which prompt wins, by rater
        </h2>
        {tested.map((v) => (
          <VerdictCard
            key={v.test_set_id}
            verdict={v}
            title={setName.get(v.test_set_id) ?? "Test set"}
            label={label}
            agentName={agentName}
            testSets={tested.length}
          />
        ))}
      </section>

      {!labelling && runs}
    </div>
  );
}

function RunsCard({
  study,
  scored,
  outputs,
}: {
  study: StudyDetail;
  scored: number;
  outputs: number;
}) {
  const label = new Map(study.results.raters.map((r) => [r.key, r.label]));
  const rejudgeRaters = study.results.raters.filter(
    (r) => r.kind === "judge" && r.key !== study.baseline_judge_model,
  );
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-normal">
          Runs in this study · {scored} of {outputs} outputs scored by a human
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="max-w-3xl text-sm text-muted-foreground">
          Each baseline run’s outputs are re-scored by the other judges without
          calling the agent again. The human scores each run on its Calibrate
          page. Scoring was meant to be done in blind mode, so the judge’s score
          couldn’t anchor theirs, but blind mode is a toggle and the setting is
          not recorded.
        </p>
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Test set</TableHead>
                <TableHead>Agent</TableHead>
                <TableHead>
                  {label.get(study.baseline_judge_model ?? "") ?? "Baseline"}
                </TableHead>
                {rejudgeRaters.map((r) => (
                  <TableHead key={r.key}>{r.label}</TableHead>
                ))}
                <TableHead>Human</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {study.runs.map((run) => (
                <RunRow key={run.run_id} run={run} raters={rejudgeRaters} />
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}

function RunRow({
  run,
  raters,
}: {
  run: StudyRunInfo;
  raters: { key: string; label: string }[];
}) {
  const scored = run.completed_cases - run.errored_cases;
  return (
    <TableRow>
      <TableCell>{run.test_set_name}</TableCell>
      <TableCell>
        <Link
          href={`/runs/${run.run_id}`}
          className="underline-offset-4 hover:underline"
        >
          {run.agent_name}
          {run.agent_version !== null && (
            <span className="ml-1.5 font-mono text-xs text-muted-foreground">
              v{run.agent_version}
            </span>
          )}
        </Link>
      </TableCell>
      <TableCell>
        <Link
          href={`/runs/${run.run_id}`}
          aria-label={`Baseline run: ${scored} of ${run.total_cases} scored, ${run.status}`}
          className="inline-flex items-center gap-2"
        >
          <RunStatusBadge status={run.status} />
          <span className="font-mono text-xs tabular-nums text-muted-foreground">
            {scored}/{run.total_cases}
          </span>
        </Link>
      </TableCell>
      {raters.map((r) => {
        const rj = run.rejudges.find((x) => x.rater === r.key);
        return (
          <TableCell key={r.key}>
            {rj ? (
              <Link
                href={`/runs/${rj.run_id}`}
                aria-label={`${r.label} re-judge: ${rj.completed_cases - rj.errored_cases} of ${rj.total_cases} scored, ${rj.status}`}
                className="inline-flex items-center gap-2"
              >
                <RunStatusBadge status={rj.status} />
                <span className="font-mono text-xs tabular-nums text-muted-foreground">
                  {rj.completed_cases - rj.errored_cases}/{rj.total_cases}
                </span>
              </Link>
            ) : (
              <span className="text-muted-foreground">—</span>
            )}
          </TableCell>
        );
      })}
      <TableCell>
        <div className="flex items-center gap-3">
          <span className="font-mono text-sm tabular-nums">
            {run.human_scored}/{run.outputs}
          </span>
          {run.status === "completed" && run.human_scored < run.outputs && (
            <Button asChild variant="outline" size="sm">
              <Link href={`/runs/${run.run_id}/calibrate`}>Score</Link>
            </Button>
          )}
        </div>
      </TableCell>
    </TableRow>
  );
}

function AgreementTable({
  study,
  label,
}: {
  study: StudyDetail;
  label: Map<string, string>;
}) {
  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Raters</TableHead>
              <TableHead className="text-right">n</TableHead>
              <TableHead>Weighted κ [95% CI]</TableHead>
              <TableHead className="text-right">Same score</TableHead>
              <TableHead className="text-right">Same pass/fail</TableHead>
              <TableHead className="text-right">Mean diff</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {study.results.agreement.map((p) => (
              <TableRow key={`${p.rater_a}|${p.rater_b}`}>
                <TableCell>
                  {label.get(p.rater_a)} vs {label.get(p.rater_b)}
                </TableCell>
                <TableCell className="text-right font-mono tabular-nums">
                  {p.n}
                </TableCell>
                <TableCell className="font-mono tabular-nums">
                  {p.weighted_kappa === null
                    ? "—"
                    : `${p.weighted_kappa.toFixed(2)}${
                        p.ci_low !== null && p.ci_high !== null
                          ? ` [${p.ci_low.toFixed(2)}, ${p.ci_high.toFixed(2)}]`
                          : ""
                      }`}
                </TableCell>
                <TableCell className="text-right font-mono tabular-nums">
                  {rate(p.exact_agreement)}
                </TableCell>
                <TableCell className="text-right font-mono tabular-nums">
                  {rate(p.pass_agreement)}
                </TableCell>
                <TableCell className="text-right font-mono tabular-nums">
                  {signed(p.mean_difference)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <p className="text-xs text-muted-foreground">
        Mean diff is the first rater minus the second: positive means the first
        scores higher.
        {study.human_scores_edited > 0 &&
          ` ${editedScoresCaveat(study.human_scores_edited)}.`}
      </p>
    </div>
  );
}

function readingText(d: StudyKappaDifference, label: Map<string, string>) {
  const a = label.get(d.rater_a);
  const b = label.get(d.rater_b);
  const ref = label.get(d.reference);
  switch (d.reading) {
    case "equivalent":
      return `Equivalent: within ±0.10 against ${ref}`;
    case "a_higher":
      return `${a} agrees more with ${ref}`;
    case "b_higher":
      return `${b} agrees more with ${ref}`;
    case "unclear":
      return "Can't tell: the interval is too wide";
    default:
      return "Needs 10+ outputs scored by all three";
  }
}

function KappaDifferenceCard({
  differences,
  label,
}: {
  differences: StudyKappaDifference[];
  label: Map<string, string>;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-normal">
          Is one judge closer than the other?
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="max-w-3xl text-sm text-muted-foreground">
          Δκ is κ(first judge, reference) minus κ(second judge, reference), over
          the outputs all three scored, with a paired bootstrap 95% interval. An
          interval inside ±0.10 counts as equivalent, and one that excludes 0
          favours a judge. Both rules come from the study protocol, written
          before any human score. Only the H1 and H2 comparisons are in it; the
          other rows are exploratory.
        </p>
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Judges</TableHead>
                <TableHead>Reference</TableHead>
                <TableHead className="text-right">n</TableHead>
                <TableHead>Δκ [95% CI]</TableHead>
                <TableHead>Reading</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {differences.map((d) => (
                <TableRow key={`${d.rater_a}|${d.rater_b}|${d.reference}`}>
                  <TableCell>
                    {label.get(d.rater_a)} vs {label.get(d.rater_b)}
                  </TableCell>
                  <TableCell>{label.get(d.reference)}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {d.n}
                  </TableCell>
                  <TableCell className="font-mono tabular-nums whitespace-nowrap">
                    {signed(d.difference)}
                    {d.ci_low !== null && d.ci_high !== null
                      ? ` [${signed(d.ci_low)}, ${signed(d.ci_high)}]`
                      : ""}
                  </TableCell>
                  <TableCell className="text-sm">
                    {readingText(d, label)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}

function RatersCard({ study }: { study: StudyDetail }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-normal">
          Raters · score, speed and cost
        </CardTitle>
      </CardHeader>
      <CardContent>
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Rater</TableHead>
                <TableHead className="text-right">Scored</TableHead>
                <TableHead className="text-right">Mean score</TableHead>
                <TableHead className="text-right">Pass rate</TableHead>
                <TableHead className="text-right">Median latency</TableHead>
                <TableHead className="text-right">Cost per 100</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {study.results.raters.map((r) => (
                <TableRow key={r.key}>
                  <TableCell>{r.label}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {r.scored}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {num(r.mean_score)}
                  </TableCell>
                  <TableCell className="text-right">
                    <PassRate rate={r.pass_rate} />
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {r.median_latency_ms === null
                      ? "—"
                      : `${Math.round(r.median_latency_ms)} ms`}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {r.cost_per_100_usd !== null
                      ? `$${r.cost_per_100_usd.toFixed(4)}`
                      : r.kind === "judge"
                        ? "unknown"
                        : "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>
    </Card>
  );
}

function VerdictCard({
  verdict,
  title,
  label,
  agentName,
  testSets,
}: {
  verdict: StudyTestSetVerdict;
  title: string;
  label: Map<string, string>;
  agentName: Map<string, string>;
  /** How many test sets get a sign test, for the multiple-testing caveat. */
  testSets: number;
}) {
  const agree =
    verdict.judges_agree === null
      ? null
      : verdict.judges_agree
        ? "Every judge picks the same winner."
        : "The judges pick different winners.";
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm font-normal">{title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Rater</TableHead>
                <TableHead className="text-right">Cases</TableHead>
                {verdict.agent_ids.map((a) => (
                  <TableHead key={a} className="text-right">
                    {agentName.get(a)}
                  </TableHead>
                ))}
                <TableHead>Winner</TableHead>
                <TableHead>Sign test</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {verdict.by_rater.map((rv) => (
                <TableRow key={rv.rater}>
                  <TableCell>{label.get(rv.rater)}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {rv.paired_cases}
                  </TableCell>
                  {rv.agents.map((a) => (
                    <TableCell
                      key={a.agent_id}
                      className={`text-right ${
                        rv.winner === a.agent_id ? "font-medium" : ""
                      }`}
                    >
                      <PassRate
                        rate={a.pass_rate}
                        className={
                          rv.winner && rv.winner !== a.agent_id
                            ? "text-muted-foreground"
                            : undefined
                        }
                      />
                    </TableCell>
                  ))}
                  <TableCell>
                    {rv.paired_cases === 0
                      ? "—"
                      : rv.winner
                        ? agentName.get(rv.winner)
                        : "Tie"}
                  </TableCell>
                  <TableCell>
                    {rv.p_value === null ? (
                      <span className="text-muted-foreground">—</span>
                    ) : (
                      <span className="inline-flex items-center gap-2 whitespace-nowrap">
                        <Verdict
                          verdict={verdictOf(rv.p_value, rv.winner === null)}
                        />
                        <span className="font-mono text-xs tabular-nums text-muted-foreground">
                          {formatP(rv.p_value)}
                        </span>
                      </span>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <p className="max-w-3xl text-sm text-muted-foreground">
          Pass rates use only the cases each rater scored for both agents. The
          sign test asks whether the cases that pass for one agent and fail for
          the other lean one way more than chance would
          {testSets > 1 &&
            `; it is not corrected for testing ${testSets} test sets`}
          {agree ? `. ${agree}` : "."}
        </p>
      </CardContent>
    </Card>
  );
}

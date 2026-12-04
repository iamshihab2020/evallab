"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, ArrowRight, Loader2, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import {
  DIRECTION_TEXT,
  DIRECTION_TINT,
  Delta,
  direction,
} from "@/components/delta";
import { Markdown } from "@/components/markdown";
import { PageHeader } from "@/components/page-header";
import { PassRate } from "@/components/pass-rate";
import {
  RunPicker,
  groupByRelation,
  groupByTestSet,
  isPickable,
} from "@/components/run-picker";
import { Badge } from "@/components/ui/badge";
import { Verdict } from "@/components/verdict";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatP, formatPct, pctDelta } from "@/lib/format";
import { modelName } from "@/lib/models";
import type {
  CaseResult,
  CompareInsight,
  PassFlipTest,
  RunCompare,
  RunListItem,
} from "@/lib/types";

type SortDir = "improved" | "regressed" | "none";

export default function ComparePage() {
  return (
    <div>
      <PageHeader
        title="Compare runs"
        blurb="Pick two completed runs against the same test set. See what improved, regressed, and stayed the same."
      />
      {/* useSearchParams needs a Suspense boundary on a prerendered route. */}
      <Suspense fallback={null}>
        <ComparePicker />
      </Suspense>
    </div>
  );
}

function ComparePicker() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const runsQuery = useQuery({
    queryKey: ["runs"],
    queryFn: () => api<RunListItem[]>("/api/v1/runs"),
  });

  const completed = useMemo(
    () => (runsQuery.data ?? []).filter((r) => r.status === "completed"),
    [runsQuery.data],
  );

  // Seeded from ?a=&b= so "Open in Compare" links and shared URLs land on the
  // pair, and kept in the URL so a comparison can be linked to.
  const [aId, setAId] = useState(() => searchParams.get("a") ?? undefined);
  const [bId, setBId] = useState(() => searchParams.get("b") ?? undefined);

  function choose(nextA: string | undefined, nextB: string | undefined) {
    setAId(nextA);
    setBId(nextB);
    const qs = new URLSearchParams();
    if (nextA) qs.set("a", nextA);
    if (nextB) qs.set("b", nextB);
    const query = qs.toString();
    router.replace(query ? `/compare?${query}` : "/compare", { scroll: false });
  }

  const a = completed.find((r) => r.id === aId);
  const b = a
    ? completed.find(
        (r) => r.id === bId && r.id !== a.id && r.test_set_id === a.test_set_id,
      )
    : undefined;
  // The lists leave out scratch and unscored runs. Lookups still use every
  // completed run, so a link to one of those still opens the comparison.
  const pickable = useMemo(() => completed.filter(isPickable), [completed]);
  const aGroups = useMemo(() => groupByTestSet(pickable), [pickable]);
  const bGroups = useMemo(
    () => (a ? groupByRelation(pickable, a) : []),
    [pickable, a],
  );

  const compareQuery = useQuery({
    queryKey: ["compare", aId, bId],
    queryFn: () => api<RunCompare>(`/api/v1/runs/compare?a=${aId}&b=${bId}`),
    enabled: !!aId && !!bId,
    retry: false,
  });

  const noRuns = !runsQuery.isLoading && completed.length < 2;

  return (
    <div>
      <div className="space-y-8">
        <div className="rounded-lg border border-border bg-card p-6 fade-up">
          {/* Top-aligned: a chosen run's name can wrap, so the two triggers
              aren't always the same height, and the labels should line up. */}
          <div className="grid grid-cols-1 items-start gap-x-3 gap-y-2 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
            <div className="min-w-0 space-y-2">
              <Label htmlFor="run-a">Run A</Label>
              <RunPicker
                id="run-a"
                groups={aGroups}
                runs={completed}
                value={a}
                onValueChange={(v) => {
                  const next = completed.find((r) => r.id === v);
                  // Keep B when it still fits the new A (same test set).
                  const keepB =
                    b &&
                    next &&
                    b.test_set_id === next.test_set_id &&
                    b.id !== v;
                  choose(v, keepB ? b.id : undefined);
                }}
                placeholder={
                  runsQuery.isLoading
                    ? "Loading runs…"
                    : pickable.length === 0
                      ? "No completed runs yet"
                      : "Pick a run"
                }
                disabled={pickable.length === 0}
              />
            </div>
            {/* Pushed down by the label's height, centred on a one-line trigger. */}
            <div className="flex justify-center sm:mt-5.5 sm:h-13 sm:items-center">
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label="Swap run A and run B"
                title="Swap run A and run B"
                disabled={!a || !b}
                onClick={() => choose(b?.id, a?.id)}
                className="text-muted-foreground"
              >
                <ArrowLeftRight aria-hidden className="rotate-90 sm:rotate-0" />
              </Button>
            </div>
            <div className="min-w-0 space-y-2">
              <Label htmlFor="run-b">Run B</Label>
              <RunPicker
                id="run-b"
                groups={bGroups}
                runs={completed}
                value={b}
                onValueChange={(v) => choose(aId, v)}
                placeholder={
                  !a
                    ? "Pick run A first"
                    : bGroups.length === 0
                      ? "No other completed run on this test set"
                      : "Pick a run"
                }
                disabled={!a || bGroups.length === 0}
              />
            </div>
          </div>
          <p className="mt-4 text-sm text-muted-foreground">
            {a ? (
              <>
                Both runs answer the same {a.total_cases} cases of{" "}
                <span className="text-foreground">{a.test_set_name}</span>.
                Every delta reads B minus A.
              </>
            ) : (
              "Run B lists only runs on run A's test set, since runs are compared case by case."
            )}
          </p>
        </div>

        {compareQuery.error && (
          <p className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive">
            {compareQuery.error.message}
          </p>
        )}

        {/* The compare call takes ~10 s locally and longer on a cold host;
            without this the static explainer just sits there. */}
        {compareQuery.isLoading && (
          <div
            role="status"
            className="flex items-center gap-3 rounded-lg border border-border bg-card p-6 text-sm text-muted-foreground fade-up"
          >
            <Loader2 aria-hidden className="h-4 w-4 animate-spin" />
            Comparing the two runs case by case. This takes about 10 seconds,
            longer if the API is waking up.
          </div>
        )}

        {!compareQuery.data &&
          !compareQuery.error &&
          !compareQuery.isLoading &&
          noRuns && <CompareEmptyState completedCount={completed.length} />}

        {!compareQuery.data &&
          !compareQuery.error &&
          !compareQuery.isLoading &&
          !noRuns && <CompareHowItWorks />}

        {/* Keyed by the pair, so nothing from one pair (the sort, an
            explanation, an open case) can show under another pair's numbers. */}
        {compareQuery.data && (
          <CompareView
            key={`${compareQuery.data.run_a.id}|${compareQuery.data.run_b.id}`}
            data={compareQuery.data}
          />
        )}
      </div>
    </div>
  );
}

/**
 * Is the delta more than noise? Only cases whose pass/fail flipped carry
 * information, so the test (and the sentence) is about those flips.
 */
function SignificanceLine({ test }: { test: PassFlipTest }) {
  const p = formatP(test.p_value);
  const flips = test.flipped_to_pass + test.flipped_to_fail;
  return (
    <div className="mt-4 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
      <Verdict verdict={test.verdict} />
      {flips === 0 ? (
        <span>
          No case changed between pass and fail across the {test.paired_cases}{" "}
          cases both runs scored, so on those cases the runs do not differ.
        </span>
      ) : (
        <span>
          {test.flipped_to_pass} {test.flipped_to_pass === 1 ? "case" : "cases"}{" "}
          went fail → pass and {test.flipped_to_fail} went pass → fail, of the{" "}
          {test.paired_cases} cases both runs scored (exact sign test, {p}
          {test.verdict === "inconclusive"
            ? `; could be noise at α = ${test.alpha}`
            : ""}
          ).
        </span>
      )}
    </div>
  );
}

function CompareEmptyState({ completedCount }: { completedCount: number }) {
  return (
    <div className="rounded-lg border border-dashed border-border p-10 text-center fade-up space-y-3">
      <p className="eyebrow">Need at least two completed runs</p>
      <p className="text-sm text-muted-foreground max-w-md mx-auto">
        You currently have {completedCount} completed run
        {completedCount === 1 ? "" : "s"}. Run the same test set against two
        agents to see a comparison here.
      </p>
      <div className="pt-2">
        <Link
          href="/runs/new"
          className="inline-flex h-9 items-center px-3.5 rounded-md bg-primary text-primary-foreground text-sm font-medium hover:bg-primary/90 transition-colors"
        >
          Start a run →
        </Link>
      </div>
    </div>
  );
}

function CompareHowItWorks() {
  return (
    <div className="rounded-lg border border-border bg-card/40 p-6 fade-up">
      <p className="eyebrow mb-4">How comparison works</p>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-6">
        {[
          {
            label: "Improved",
            desc: "B's score is higher than A's on the same case.",
            tag: "Δ +",
            tone: DIRECTION_TEXT.better,
          },
          {
            label: "Regressed",
            desc: "B's score is lower than A's on the same case.",
            tag: "Δ −",
            tone: DIRECTION_TEXT.worse,
          },
          {
            label: "Unchanged",
            desc: "Both runs scored the case the same.",
            tag: "Δ 0",
            tone: "text-muted-foreground",
          },
        ].map((b) => (
          <div key={b.label} className="space-y-1">
            <div className="flex items-baseline gap-2">
              <span className={`font-mono text-xs ${b.tone}`}>{b.tag}</span>
              <span className="text-sm font-medium">{b.label}</span>
            </div>
            <p className="text-xs text-muted-foreground leading-relaxed">
              {b.desc}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}

function CompareView({ data }: { data: RunCompare }) {
  const [sort, setSort] = useState<SortDir>("none");
  const [open, setOpen] = useState<{ a: CaseResult; b: CaseResult } | null>(
    null,
  );
  // The dialog has no trigger element, so it can't restore focus by itself.
  const returnFocus = useRef<HTMLElement | null>(null);

  const pa = data.run_a.stats?.pass_rate ?? 0;
  const pb = data.run_b.stats?.pass_rate ?? 0;
  const delta = pctDelta(pa, pb);

  const aBy = new Map(data.run_a.case_results.map((c) => [c.test_case_id, c]));
  const bBy = new Map(data.run_b.case_results.map((c) => [c.test_case_id, c]));
  const sharedIds = [...aBy.keys()].filter((id) => bBy.has(id));

  const rows = sharedIds.map((id) => {
    const a = aBy.get(id)!;
    const b = bBy.get(id)!;
    const errored = !!(
      a.error ||
      b.error ||
      a.judge_score == null ||
      b.judge_score == null
    );
    const d = !errored ? b.judge_score! - a.judge_score! : 0;
    return { id, a, b, errored, delta: d };
  });

  if (sort === "improved") rows.sort((x, y) => y.delta - x.delta);
  if (sort === "regressed") rows.sort((x, y) => x.delta - y.delta);

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-border bg-card p-6 fade-up">
        <p className="eyebrow">Pass-rate delta</p>
        <p className="mt-3 text-3xl sm:text-4xl font-light tracking-tight tabular-nums">
          <span className="text-muted-foreground text-base mr-2">A</span>
          {formatPct(pa)}
          <span aria-hidden className="mx-3 text-muted-foreground/40">
            ·
          </span>
          <span className="text-muted-foreground text-base mr-2">B</span>
          {formatPct(pb)}
          <span aria-hidden className="mx-3 text-muted-foreground/40">
            ·
          </span>
          <span className="text-muted-foreground text-base mr-2">Δ</span>
          <Delta value={delta} className="font-sans font-light" />
          <span className="text-muted-foreground text-base ml-1.5">pts</span>
        </p>
        {data.significance && <SignificanceLine test={data.significance} />}
      </div>

      <SameAgentVersionBanner runA={data.run_a} runB={data.run_b} />

      <ConfigDiffBanner data={data} />

      <DiffExplainer aId={data.run_a.id} bId={data.run_b.id} />

      <DimensionDelta runA={data.run_a} runB={data.run_b} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <RunStatsCard label="Run A" run={data.run_a} />
        <RunStatsCard label="Run B" run={data.run_b} />
      </div>

      <div className="text-sm text-muted-foreground">
        {data.cases_improved.length} improved · {data.cases_regressed.length}{" "}
        regressed · {data.cases_unchanged.length} unchanged
        {data.cases_errored.length > 0 && (
          <> · {data.cases_errored.length} errored</>
        )}
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">Per-case diff</h2>
          <div className="flex gap-2 text-xs">
            <button
              type="button"
              aria-pressed={sort === "none"}
              onClick={() => setSort("none")}
              className={`rounded px-2 py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${sort === "none" ? "bg-muted text-foreground" : "text-muted-foreground hover:text-foreground"}`}
            >
              Default
            </button>
            <button
              type="button"
              aria-pressed={sort === "improved"}
              onClick={() => setSort("improved")}
              className={`rounded px-2 py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${sort === "improved" ? "bg-muted text-foreground" : "text-muted-foreground hover:text-foreground"}`}
            >
              Most improved
            </button>
            <button
              type="button"
              aria-pressed={sort === "regressed"}
              onClick={() => setSort("regressed")}
              className={`rounded px-2 py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${sort === "regressed" ? "bg-muted text-foreground" : "text-muted-foreground hover:text-foreground"}`}
            >
              Most regressed
            </button>
          </div>
        </div>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Input</TableHead>
              <TableHead className="text-right">A</TableHead>
              <TableHead className="text-right">B</TableHead>
              <TableHead className="text-right">Δ</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => {
              const bg = r.errored ? "" : DIRECTION_TINT[direction(r.delta)];
              return (
                <TableRow
                  key={r.id}
                  className={`cursor-pointer ${bg}`}
                  onClick={() => {
                    // A mouse click on the row: nothing to send focus back to.
                    returnFocus.current = null;
                    setOpen({ a: r.a, b: r.b });
                  }}
                >
                  <TableCell className="max-w-md text-sm">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        returnFocus.current = e.currentTarget;
                        setOpen({ a: r.a, b: r.b });
                      }}
                      className="w-full max-w-md truncate text-left rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      {extractInput(r.a)}
                    </button>
                  </TableCell>
                  <TableCell className="text-right">
                    {r.a.error ? (
                      <Badge variant="destructive">err</Badge>
                    ) : (
                      <Badge variant="secondary">{r.a.judge_score}</Badge>
                    )}
                  </TableCell>
                  <TableCell className="text-right">
                    {r.b.error ? (
                      <Badge variant="destructive">err</Badge>
                    ) : (
                      <Badge variant="secondary">{r.b.judge_score}</Badge>
                    )}
                  </TableCell>
                  <TableCell className="text-right">
                    <Delta value={r.errored ? null : r.delta} digits={0} />
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>

      <Dialog open={!!open} onOpenChange={(v) => !v && setOpen(null)}>
        <DialogContent
          className="sm:max-w-4xl max-h-[80vh] overflow-y-auto"
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            returnFocus.current?.focus();
          }}
        >
          <DialogHeader>
            <DialogTitle>Case comparison</DialogTitle>
          </DialogHeader>
          {open && (
            <div className="space-y-4 text-sm">
              <p className="font-medium">{extractInput(open.a)}</p>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <CaseSide label="Run A" cr={open.a} />
                <CaseSide label="Run B" cr={open.b} />
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

/**
 * What actually differs between the two configurations (PRD D3).
 *
 * The zero-axis case is the one worth reading: identical configs still produce
 * different scores at temperature > 0, so a delta there is variance, not a result.
 * The two-or-more case is the one that invalidates an A/B — the delta cannot be
 * attributed to any single change.
 */
/**
 * Readable names for the hashed config fields (services/manifest.py
 * HASHED_FIELDS) that the compare endpoint lists in config_diff.
 */
const CONFIG_FIELD_LABEL: Record<string, string> = {
  provider: "agent provider",
  model: "agent model",
  temperature: "temperature",
  max_tokens: "token limit",
  agent_version_id: "prompt version",
  judge_provider: "judge provider",
  judge_model: "judge model",
  judge_rubric_id: "rubric",
  judge_rubric_version: "rubric",
  test_set_id: "test set",
  test_set: "test set",
};

const configFieldLabel = (field: string) =>
  CONFIG_FIELD_LABEL[field] ?? field.replaceAll("_", " ");

function ConfigDiffBanner({ data }: { data: RunCompare }) {
  // Both manifests are needed to distinguish "identical" from "unknown". A run
  // whose pinned agent version is gone has no manifest, and claiming its config
  // matches would be a guess.
  if (!data.run_a.manifest || !data.run_b.manifest) return null;

  const diff = data.config_diff.map(configFieldLabel);
  const hash = data.run_a.manifest.config_hash_short;

  if (diff.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-4 text-sm">
        <p>
          <span className="font-medium">Identical configuration.</span> Both
          runs hash to <span className="font-mono">{hash}</span>, so any delta
          below is run-to-run variation rather than a change you made.
        </p>
      </div>
    );
  }

  if (diff.length === 1) {
    return (
      <div className="rounded-lg border border-border bg-card p-4 text-sm text-muted-foreground">
        <p>
          One axis changed:{" "}
          <span className="font-medium text-foreground">{diff[0]}</span>. The
          delta below is attributable to it.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-destructive/30 bg-destructive/[0.04] p-4 text-sm">
      <p>
        <span className="font-medium text-destructive">
          {diff.length} axes changed at once.
        </span>{" "}
        <span className="font-medium">{diff.join(", ")}</span>. The delta below
        cannot be attributed to any single one of them — change one axis per
        comparison.
      </p>
    </div>
  );
}

function SameAgentVersionBanner({
  runA,
  runB,
}: {
  runA: RunCompare["run_a"];
  runB: RunCompare["run_b"];
}) {
  if (
    runA.agent_id !== runB.agent_id ||
    runA.agent_version == null ||
    runB.agent_version == null ||
    runA.agent_version === runB.agent_version
  ) {
    return null;
  }
  const va = runA.agent_version;
  const vb = runB.agent_version;
  return (
    <div className="rounded-lg border border-foreground/20 bg-foreground/[0.04] p-4 text-sm">
      <p>
        <span className="font-medium">
          Same agent, different prompt versions.
        </span>{" "}
        Run A ran <span className="font-mono">v{va}</span>, Run B ran{" "}
        <span className="font-mono">v{vb}</span> of{" "}
        <Link href={`/agents/${runA.agent_id}`} className="lime-underline">
          {runA.agent_name}
        </Link>
        . This is the eval-driven prompt-iteration loop.
      </p>
    </div>
  );
}

function RunStatsCard({
  label,
  run,
}: {
  label: string;
  run: RunCompare["run_a"];
}) {
  const s = run.stats;
  return (
    <div className="rounded-md border p-4 space-y-2">
      <div className="flex items-center justify-between gap-3">
        <h3 className="font-semibold">{label}</h3>
        <span className="text-sm text-muted-foreground text-right">
          {run.agent_name}
          {run.agent_version != null && (
            <span className="ml-2 font-mono text-xs">v{run.agent_version}</span>
          )}
        </span>
      </div>
      {/* A run and its re-judges share agent, version and outputs; only the
          judge tells them apart. */}
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span>
          judge <span className="font-mono">{modelName(run.judge_model)}</span>
        </span>
        {run.source_run_id && (
          <Badge asChild variant="outline">
            <Link
              href={`/runs/${run.source_run_id}`}
              title={`Re-scores the stored outputs of run ${run.source_run_id.slice(0, 8)}`}
            >
              re-judge of {run.source_run_id.slice(0, 8)}
            </Link>
          </Badge>
        )}
      </div>
      {s && (
        <>
          <PassRate
            rate={s.pass_rate}
            passed={s.passed_cases}
            scored={s.successful_cases}
            className="block text-2xl font-semibold"
          />
          <div className="text-sm text-muted-foreground">
            avg {s.avg_score.toFixed(2)} · {s.successful_cases}/{s.total_cases}{" "}
            scored
          </div>
          {s.tokens_total > 0 && (
            <div className="text-xs text-muted-foreground font-mono tabular-nums">
              {compactTokens(s.tokens_total)} tok
              {s.estimated_cost_usd > 0
                ? ` · ~$${s.estimated_cost_usd.toFixed(4)}`
                : ""}
            </div>
          )}
          <div className="space-y-1 pt-2">
            {[1, 2, 3, 4, 5].map((i) => {
              const n = s.score_distribution[String(i)] ?? 0;
              const pct =
                s.successful_cases > 0 ? (n / s.successful_cases) * 100 : 0;
              return (
                <div key={i} className="flex items-center gap-2">
                  <span className="w-3 text-xs tabular-nums">{i}</span>
                  <div className="h-2 flex-1 rounded bg-muted overflow-hidden">
                    <div
                      className="h-full bg-foreground/70"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                  <span className="w-6 text-right text-xs tabular-nums">
                    {n}
                  </span>
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}

function compactTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(n >= 10_000 ? 0 : 1)}k`;
  return n.toString();
}

const COMPARE_DIMENSIONS: Array<{ key: string; label: string }> = [
  { key: "accuracy", label: "Accuracy" },
  { key: "completeness", label: "Completeness" },
  { key: "tone", label: "Tone" },
  { key: "safety", label: "Safety" },
];

function DimensionDelta({
  runA,
  runB,
}: {
  runA: RunCompare["run_a"];
  runB: RunCompare["run_b"];
}) {
  const da = runA.stats?.per_dimension;
  const db = runB.stats?.per_dimension;
  if (!da || !db) return null;

  return (
    <div className="rounded-lg border border-border bg-card p-6 fade-up">
      <p className="eyebrow mb-4">Dimension deltas</p>
      <div className="space-y-2.5">
        {COMPARE_DIMENSIONS.map(({ key, label }) => {
          const a = da[key] ?? 0;
          const b = db[key] ?? 0;
          const d = b - a;
          return (
            <div
              key={key}
              className="grid grid-cols-[8rem_1fr_1fr_4rem] items-center gap-3 text-sm"
            >
              <span className="text-muted-foreground">{label}</span>
              <div className="flex items-center gap-2">
                <span className="font-mono tabular-nums w-10 text-right">
                  {a.toFixed(2)}
                </span>
                <div className="flex-1 h-1.5 rounded-full bg-secondary overflow-hidden">
                  <div
                    className="h-full rounded-full bg-foreground/40"
                    style={{ width: `${(a / 5) * 100}%` }}
                  />
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span className="font-mono tabular-nums w-10 text-right">
                  {b.toFixed(2)}
                </span>
                <div className="flex-1 h-1.5 rounded-full bg-secondary overflow-hidden">
                  <div
                    className="h-full rounded-full bg-foreground/80"
                    style={{ width: `${(b / 5) * 100}%` }}
                  />
                </div>
              </div>
              <Delta value={d} digits={2} className="text-right" />
            </div>
          );
        })}
      </div>
    </div>
  );
}

function CaseSide({ label, cr }: { label: string; cr: CaseResult }) {
  return (
    <div className="space-y-2 rounded border p-3">
      <div className="flex items-center justify-between">
        <p className="font-semibold">{label}</p>
        {cr.error ? (
          <Badge variant="destructive">err</Badge>
        ) : (
          <Badge variant="secondary">score {cr.judge_score}</Badge>
        )}
      </div>
      {cr.error ? (
        <pre className="text-xs text-destructive whitespace-pre-wrap">
          {cr.error}
        </pre>
      ) : (
        <>
          <div>
            <p className="text-xs uppercase text-muted-foreground">Output</p>
            {cr.agent_output && (
              <Markdown text={cr.agent_output} className="text-sm" />
            )}
          </div>
          {cr.judge_reasoning && (
            <div>
              <p className="text-xs uppercase text-muted-foreground">Judge</p>
              <Markdown text={cr.judge_reasoning} className="text-sm" />
            </div>
          )}
        </>
      )}
    </div>
  );
}

function extractInput(cr: CaseResult): string {
  if (!cr.agent_prompt_sent) return cr.error || "—";
  const idx = cr.agent_prompt_sent.indexOf("USER:\n");
  return idx >= 0 ? cr.agent_prompt_sent.slice(idx + 6) : cr.agent_prompt_sent;
}

function DiffExplainer({ aId, bId }: { aId: string; bId: string }) {
  const [insight, setInsight] = useState<CompareInsight | null>(null);
  const mutation = useMutation({
    mutationFn: () =>
      api<CompareInsight>(`/api/v1/runs/compare/explain?a=${aId}&b=${bId}`, {
        method: "POST",
      }),
  });

  function explain() {
    // Callbacks passed to mutate() don't fire once this component unmounts.
    // The view is keyed by the pair, so an explanation that resolves after
    // the user switched pairs is dropped instead of landing on the new pair.
    mutation.mutate(undefined, {
      onSuccess: (data) => {
        setInsight(data);
        toast.success("Diff explanation ready");
      },
      onError: (err: unknown) => {
        const msg =
          err instanceof Error ? err.message : "Failed to explain diff";
        toast.error(msg);
      },
    });
  }

  if (insight === null) {
    return (
      <div className="relative overflow-hidden rounded-lg border border-border bg-card fade-up">
        <span
          aria-hidden
          className="absolute inset-y-0 left-0 w-px bg-gradient-to-b from-transparent via-foreground/40 to-transparent"
        />
        <div className="grid gap-6 p-6 sm:grid-cols-[1fr_auto] sm:items-center sm:gap-10 sm:p-7">
          <div className="space-y-3">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border bg-background">
                <Sparkles className="h-3.5 w-3.5" />
              </span>
              <p className="eyebrow !text-foreground">Diff explanation</p>
            </div>
            <h3 className="text-xl font-medium tracking-tight">
              Why did scores change between A and B?
            </h3>
            <p className="text-sm text-muted-foreground max-w-xl">
              Send both prompts, summary stats, and the cases that diverged most
              to the judge model. It returns the behavioral patterns that moved
              the score — not just the numbers.
            </p>
            <ul className="flex flex-wrap gap-x-5 gap-y-1.5 pt-1 text-[11px] font-mono uppercase tracking-widest text-muted-foreground">
              <li className="flex items-center gap-1.5">
                <span className="h-1 w-1 rounded-full bg-foreground/60" />1 LLM
                call
              </li>
              <li className="flex items-center gap-1.5">
                <span className="h-1 w-1 rounded-full bg-foreground/60" />
                ~5–10s
              </li>
              <li className="flex items-center gap-1.5">
                <span className="h-1 w-1 rounded-full bg-foreground/60" />
                cached per pair
              </li>
            </ul>
          </div>
          <div className="flex sm:flex-col sm:items-end sm:gap-2">
            <Button
              type="button"
              onClick={explain}
              disabled={mutation.isPending}
              className="gap-2"
            >
              {mutation.isPending ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Analyzing…
                </>
              ) : (
                <>
                  Explain the difference
                  <ArrowRight className="h-3.5 w-3.5" />
                </>
              )}
            </Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-6 space-y-4 fade-up">
      <p className="eyebrow">Diff explanation</p>
      <p className="text-sm leading-relaxed">{insight.summary}</p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
        <ThemeList
          label="Why scores improved"
          items={insight.improved_themes}
          empty="No improvement themes."
        />
        <ThemeList
          label="Why scores regressed"
          items={insight.regressed_themes}
          empty="No regression themes."
          tone="destructive"
        />
      </div>
    </div>
  );
}

function ThemeList({
  label,
  items,
  empty,
  tone,
}: {
  label: string;
  items: string[];
  empty: string;
  tone?: "destructive";
}) {
  return (
    <div className="space-y-2">
      <p
        className={`eyebrow ${tone === "destructive" ? "text-destructive" : ""}`}
      >
        {label}
      </p>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ul className="text-sm space-y-1.5">
          {items.map((t, i) => (
            <li key={i} className="flex gap-2">
              <span className="text-muted-foreground">·</span>
              <span>{t}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

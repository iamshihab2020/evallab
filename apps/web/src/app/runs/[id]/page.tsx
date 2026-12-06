"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Download, Eye } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";

import { CutOffBadge } from "@/components/cut-off-badge";
import { Markdown } from "@/components/markdown";
import { PageHeader } from "@/components/page-header";
import { QueryError } from "@/components/query-error";
import { DetailSkeleton } from "@/components/skeleton";
import { PassRate } from "@/components/pass-rate";
import { ReplayDialog } from "@/components/replay-dialog";
import { RunRetirementNotes } from "@/components/retirement-notice";
import { RejudgeDialog, RetryCasesButton } from "@/components/run-actions";
import { RunStatusBadge } from "@/components/run-label";
import { api } from "@/lib/api";
import { isCutOff } from "@/lib/cut-off";
import { downloadFile } from "@/lib/download";
import { useHydrated } from "@/lib/use-hydrated";
import { formatDateTime, toPct } from "@/lib/format";
import type {
  CaseResult,
  FailureCluster,
  RunDetail,
  RunManifest,
} from "@/lib/types";

import { toast } from "sonner";

const GLOSSARY_KEY = "evallab.runs.glossary.dismissed";

function readGlossaryDismissed(): boolean {
  try {
    return localStorage.getItem(GLOSSARY_KEY) === "true";
  } catch {
    // No `window` during SSR, or storage blocked.
    return false;
  }
}

const detailKey = (id: string) => ["runs", id];

export default function RunDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: detailKey(id),
    queryFn: () => api<RunDetail>(`/api/v1/runs/${id}`),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "pending" || status === "running" ? 2000 : false;
    },
  });

  if (isLoading) return <DetailSkeleton />;
  if (error)
    return <QueryError error={error} what="run" onRetry={() => refetch()} />;
  if (!data) return null;
  return (
    <div>
      <PageHeader
        back={{ href: "/runs", label: "Runs" }}
        eyebrow={
          <>
            <Link
              href="/runs"
              className="hover:text-foreground transition-colors"
            >
              Runs
            </Link>
            <span className="mx-1.5 opacity-40">/</span>
            <span className="font-mono normal-case">{data.id.slice(0, 8)}</span>
          </>
        }
        title={
          <span className="flex items-baseline gap-3 flex-wrap">
            <span>Run</span>
            <RunStatusBadge status={data.status} />
            {data.errored_cases > 0 && (
              <Badge variant="destructive">{data.errored_cases} errored</Badge>
            )}
          </span>
        }
        action={
          <div className="flex flex-wrap items-center gap-2">
            <RetryCasesButton run={data} />
            <ReplayDialog run={data} />
            <RejudgeDialog run={data} />
            {data.status === "completed" && (
              <Button asChild variant="outline">
                <Link href={`/runs/${data.id}/calibrate`}>Calibrate judge</Link>
              </Button>
            )}
            <Button
              variant="outline"
              disabled={data.status !== "completed"}
              onClick={async () => {
                try {
                  await downloadFile(
                    `/api/v1/runs/${data.id}/export?format=md`,
                    `evallab-run-${data.id}.md`,
                  );
                } catch (e) {
                  toast.error(
                    e instanceof Error ? e.message : "Download failed",
                  );
                }
              }}
            >
              <Download aria-hidden className="h-3.5 w-3.5" />
              Download Markdown
            </Button>
          </div>
        }
      />

      <div className="space-y-8">
        <RunRetirementNotes run={data} />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-xs fade-up">
          <MetaItem
            label="Test set"
            value={
              <Link
                href={`/test-sets/${data.test_set_id}`}
                className="lime-underline"
              >
                {data.test_set_name}
              </Link>
            }
          />
          <MetaItem
            label="Agent"
            value={
              <span className="inline-flex items-baseline gap-2">
                <Link
                  href={`/agents/${data.agent_id}`}
                  className="lime-underline"
                >
                  {data.agent_name}
                </Link>
                {data.agent_version != null && data.origin !== "imported" && (
                  <Badge
                    variant="secondary"
                    className="font-mono text-[10px] px-1.5 py-0"
                  >
                    v{data.agent_version}
                  </Badge>
                )}
                {data.origin === "imported" && (
                  <Badge
                    variant="outline"
                    className="text-[10px] px-1.5 py-0"
                    title="These outputs were imported from a file. The model was not called here; only the judge ran."
                  >
                    imported
                  </Badge>
                )}
                {data.agent_endpoint && (
                  <Badge
                    variant="outline"
                    className="font-mono text-[10px] px-1.5 py-0 max-w-full truncate"
                    title={`The agent was called at ${data.agent_endpoint}, not on Groq. The key was used for the run only.`}
                  >
                    via {endpointHost(data.agent_endpoint)}
                  </Badge>
                )}
              </span>
            }
          />
          <MetaItem
            label="Judge"
            value={
              <span className="inline-flex flex-wrap items-baseline gap-2">
                <span className="font-mono">{data.judge_model}</span>
                {data.source_run_id && (
                  <Link
                    href={`/runs/${data.source_run_id}`}
                    className="lime-underline text-muted-foreground"
                    title="This run scored another run's stored outputs; the agent was not called again."
                  >
                    re-judge of {data.source_run_id.slice(0, 8)}
                  </Link>
                )}
              </span>
            }
          />
          <MetaItem
            label="Started"
            value={
              <span className="font-mono">
                {formatDateTime(data.started_at)}
              </span>
            }
          />
        </div>

        {data.test_set_domain_context && (
          <div className="rounded-lg border border-border bg-card px-4 py-3 fade-up">
            <p className="eyebrow">Domain</p>
            <p className="mt-1 text-sm text-muted-foreground leading-relaxed whitespace-pre-wrap">
              {data.test_set_domain_context}
            </p>
          </div>
        )}

        {data.error && (
          <Card className="border-destructive">
            <CardHeader>
              <CardTitle className="text-destructive">Run failed</CardTitle>
            </CardHeader>
            <CardContent>
              <pre className="whitespace-pre-wrap text-sm">{data.error}</pre>
            </CardContent>
          </Card>
        )}

        {(data.status === "running" || data.status === "pending") && (
          <RunningView data={data} />
        )}

        {data.status === "completed" && data.stats && (
          <CompletedView data={data} />
        )}
      </div>
    </div>
  );
}

function MetaItem({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-card px-4 py-3">
      <p className="eyebrow">{label}</p>
      <p className="mt-1 text-sm">{value}</p>
    </div>
  );
}

function Glossary() {
  const hydrated = useHydrated();
  const [open, setOpen] = useState<boolean>(() => !readGlossaryDismissed());

  // The server can't read localStorage, so it renders the panel expanded.
  // Match that during hydration, then let the stored preference take over.
  const expanded = hydrated ? open : true;

  function dismiss() {
    setOpen(false);
    try {
      localStorage.setItem(GLOSSARY_KEY, "true");
    } catch {}
  }

  if (!expanded) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="text-xs text-muted-foreground hover:text-foreground"
      >
        ? What am I looking at
      </button>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-5 fade-up">
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-2 max-w-2xl">
          <p className="eyebrow">What am I looking at</p>
          <p className="text-sm text-muted-foreground leading-relaxed">
            <span className="text-foreground">Pass rate</span> = % of scored
            cases ≥ 4. The <span className="text-foreground">judge </span>is a
            second LLM call that scores the agent&apos;s response 1–5 against
            the case&apos;s expected behavior, at temperature 0. That reduces
            run-to-run variation but does not remove it: the same output can get
            a different score on another run.
            <span className="text-foreground"> Errored</span> cases (network
            blips, malformed JSON) are excluded from stats but reported
            separately below.
          </p>
        </div>
        <button
          onClick={dismiss}
          className="text-xs text-muted-foreground hover:text-foreground"
        >
          Got it
        </button>
      </div>
    </div>
  );
}

/** Big serif italic numeral that counts up from 0 to value over 800ms. */
function CountUp({
  value,
  format,
}: {
  value: number;
  format: (n: number) => string;
}) {
  const reduce = useReducedMotion();
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (reduce) return;
    const start = performance.now();
    const dur = 800;
    let raf = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / dur);
      const eased = 1 - Math.pow(1 - t, 3);
      setShown(value * eased);
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, reduce]);
  // With reduced motion the number is simply there, no count.
  return <>{format(reduce ? value : shown)}</>;
}

function RunningView({ data }: { data: RunDetail }) {
  const total = data.total_cases || 0;
  // completed_cases counts every finished case, errored ones included.
  const done = data.completed_cases || 0;
  const scored = Math.max(0, done - data.errored_cases);
  const pct = total ? Math.round((done / total) * 100) : 0;
  const recent = [...data.case_results]
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(0, 5);

  // Build a slot for every case (filled or pending)
  const filledByIndex = new Map<number, CaseResult>();
  data.case_results.forEach((cr, i) => filledByIndex.set(i, cr));
  const slots = Array.from(
    { length: Math.max(total, data.case_results.length) },
    (_, i) => filledByIndex.get(i),
  );

  // Estimate remaining time at 28 RPM. A normal run makes 2 calls per case
  // (agent, then judge); a re-judge reuses stored outputs and only judges.
  // An imported run only judges as well: its outputs came from a file.
  const callsPerCase = data.source_run_id || data.origin === "imported" ? 1 : 2;
  const remaining = Math.max(0, total - done);
  const remainingSec = Math.ceil((remaining * callsPerCase * 60) / 28);
  const remainingTxt =
    remainingSec === 0
      ? "—"
      : remainingSec >= 60
        ? `~${Math.floor(remainingSec / 60)}m ${remainingSec % 60}s left`
        : `~${remainingSec}s left`;

  return (
    <div className="space-y-8">
      <section className="rounded-lg border border-border bg-card p-6 fade-up space-y-5">
        <div className="flex items-end justify-between gap-4 flex-wrap">
          <div className="space-y-1">
            <p className="eyebrow">In progress</p>
            <p className="text-5xl font-light tracking-tight tabular-nums leading-none">
              <CountUp value={pct} format={(n) => `${n.toFixed(0)}%`} />
            </p>
            <p className="text-sm text-muted-foreground">
              {scored} of {total} cases scored
              {data.errored_cases > 0 &&
                ` · ${data.errored_cases} errored`} ·{" "}
              <span className="text-foreground font-mono">{remainingTxt}</span>
            </p>
          </div>
          <div className="hidden sm:flex items-center gap-2 text-xs font-mono text-muted-foreground">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full rounded-full bg-foreground opacity-50 animate-ping" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-foreground" />
            </span>
            polling every 2s
          </div>
        </div>

        <div className="h-1 rounded-full bg-secondary overflow-hidden">
          <div
            className="h-full rounded-full bg-foreground transition-all duration-500"
            style={{ width: `${pct}%` }}
          />
        </div>

        {total > 0 && (
          <div>
            <p className="eyebrow mb-2.5">Cases ({total})</p>
            <CaseDotGrid slots={slots} />
          </div>
        )}
      </section>

      <section className="space-y-3">
        <p className="eyebrow">Recent results</p>
        {recent.length === 0 ? (
          <div className="rounded-lg border border-dashed border-border p-6 text-sm text-muted-foreground text-center">
            Waiting for first result…
          </div>
        ) : (
          <ul className="rounded-lg border border-border bg-card divide-y divide-border overflow-hidden">
            {recent.map((r) => (
              <li
                key={r.id}
                className="flex items-center gap-3 px-4 py-3 text-sm"
              >
                {r.error ? (
                  <Badge variant="destructive">err</Badge>
                ) : (
                  <Badge variant="pass">score {r.judge_score}</Badge>
                )}
                <span className="flex-1 truncate text-muted-foreground">
                  {r.error ? r.error : r.judge_reasoning}
                </span>
                {r.agent_latency_ms != null && (
                  <span className="font-mono text-xs text-muted-foreground tabular-nums">
                    {r.agent_latency_ms}ms
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Fixed at creation, so it is just as true mid-run — and this is where you
          catch having launched the wrong version before waiting three minutes. */}
      {data.manifest && <RunConfiguration manifest={data.manifest} />}
    </div>
  );
}

/** Compact case grid — fills as cases complete. Color = score. */
function CaseDotGrid({ slots }: { slots: (CaseResult | undefined)[] }) {
  return (
    <div
      className="grid gap-1.5"
      style={{ gridTemplateColumns: "repeat(auto-fill, minmax(20px, 1fr))" }}
    >
      {slots.map((cr, i) => {
        if (!cr) {
          return (
            <span
              key={i}
              className="aspect-square rounded-sm border border-border/60"
              title={`Case ${i + 1} · pending`}
            />
          );
        }
        if (cr.error) {
          return (
            <span
              key={cr.id}
              className="aspect-square rounded-sm bg-destructive/70"
              title={`Case ${i + 1} · errored`}
            />
          );
        }
        const score = cr.judge_score ?? 0;
        const opacity = 0.25 + (score - 1) * 0.18;
        return (
          <span
            key={cr.id}
            className="aspect-square rounded-sm bg-foreground"
            style={{ opacity }}
            title={`Case ${i + 1} · score ${score}`}
          />
        );
      })}
    </div>
  );
}

function CompletedView({ data }: { data: RunDetail }) {
  const s = data.stats!;
  const ordered = [...data.case_results].sort((a, b) =>
    a.created_at.localeCompare(b.created_at),
  );
  const showCost = s.tokens_total > 0;
  const maxTokens = data.manifest?.max_tokens ?? null;
  const replies = data.case_results.filter((c) => c.agent_output !== null);
  const cutOff = replies.filter((c) => isCutOff(c, maxTokens)).length;

  return (
    <div className="space-y-10">
      {/* Hero — pass rate + KPI grid + cases at a glance, one tight section */}
      <section className="rounded-lg border border-border bg-card p-6 sm:p-8 fade-up">
        <div className="grid grid-cols-1 lg:grid-cols-[1.4fr_1fr] gap-8">
          <div className="space-y-3">
            <div className="flex items-center gap-2">
              <p className="eyebrow">Pass rate</p>
              {s.errored_cases > 0 && (
                <Badge variant="destructive">
                  Partial · {s.successful_cases}/{s.total_cases} scored
                </Badge>
              )}
            </div>
            <p className="text-7xl sm:text-8xl font-light tracking-tight tabular-nums leading-none">
              <CountUp
                value={toPct(s.pass_rate)}
                format={(n) => `${n.toFixed(1)}%`}
              />
            </p>
            <p className="text-sm text-muted-foreground max-w-md">
              {s.passed_cases} of {s.successful_cases} scored cases passed
              (judge score ≥ 4).
              {s.errored_cases > 0 &&
                ` ${s.errored_cases} ${s.errored_cases === 1 ? "case" : "cases"} errored and ${s.errored_cases === 1 ? "is" : "are"} left out of the rate.`}
            </p>
          </div>
          <div
            className={`grid ${showCost ? "grid-cols-2 md:grid-cols-4 lg:grid-cols-2" : "grid-cols-3"} gap-px bg-border rounded-md overflow-hidden self-start`}
          >
            <KpiCell
              label="Avg"
              value={
                <CountUp value={s.avg_score} format={(n) => n.toFixed(2)} />
              }
            />
            <KpiCell
              label="Scored"
              value={`${s.successful_cases}/${s.total_cases}`}
              mono
            />
            <KpiCell
              label="Errored"
              value={s.errored_cases.toString()}
              mono
              tone={s.errored_cases > 0 ? "destructive" : undefined}
            />
            {showCost && (
              <KpiCell
                label="Cost"
                value={
                  <span
                    title={`${s.tokens_total.toLocaleString()} tok (${s.tokens_in.toLocaleString()} in · ${s.tokens_out.toLocaleString()} out)`}
                  >
                    {s.has_unpriced_calls ? (
                      <>
                        unknown{" "}
                        <span className="text-xs text-muted-foreground">
                          · {formatCompact(s.tokens_total)} tok
                        </span>
                      </>
                    ) : s.estimated_cost_usd > 0 ? (
                      `~$${s.estimated_cost_usd.toFixed(4)}`
                    ) : (
                      `${formatCompact(s.tokens_total)} tok`
                    )}
                  </span>
                }
                mono
              />
            )}
          </div>
        </div>

        {ordered.length > 0 && (
          <div className="mt-7 pt-6 border-t border-border/60">
            <div className="flex items-baseline justify-between mb-2.5">
              <p className="eyebrow">Cases at a glance</p>
              <p className="text-[10px] font-mono text-muted-foreground">
                <span className="inline-block h-1.5 w-1.5 rounded-sm bg-foreground mr-1" />
                score 5
                <span className="inline-block h-1.5 w-1.5 rounded-sm bg-foreground/40 mx-1 ml-3" />
                score 1
                <span className="inline-block h-1.5 w-1.5 rounded-sm bg-destructive/70 mx-1 ml-3" />
                error
              </p>
            </div>
            <CaseDotGrid slots={ordered} />
          </div>
        )}
      </section>

      {cutOff > 0 && (
        <div
          role="note"
          className="rounded-lg border border-foreground/20 bg-foreground/[0.04] p-4 text-sm"
        >
          {`${cutOff} of ${replies.length} replies hit the max_tokens limit (${maxTokens}) and were cut off; the judge scored the cut-off text.`}
        </div>
      )}

      <Glossary />

      {data.manifest && <RunConfiguration manifest={data.manifest} />}

      {s.per_dimension && <DimensionStrip dims={s.per_dimension} />}

      {/* Distribution + Per-category side by side */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-8 fade-up">
        <div className="space-y-3">
          <p className="eyebrow">Score distribution</p>
          <ScoreDistribution
            distribution={s.score_distribution}
            total={s.successful_cases}
          />
        </div>
        <div className="space-y-3">
          <p className="eyebrow">Per category</p>
          <div className="rounded-lg border border-border bg-card overflow-hidden">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="text-xs">Category</TableHead>
                  <TableHead className="text-right text-xs">N</TableHead>
                  <TableHead className="text-right text-xs">Pass</TableHead>
                  <TableHead className="text-right text-xs">Avg</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {Object.entries(s.per_category).map(([cat, c]) => (
                  <TableRow key={cat}>
                    <TableCell className="capitalize">{cat}</TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {c.count}
                    </TableCell>
                    <TableCell className="text-right">
                      <PassRate rate={c.pass_rate} />
                    </TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {c.avg_score.toFixed(2)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </div>
      </section>

      <FailurePatterns runId={data.id} clusters={data.failure_clusters} />

      {/* Worst cases — 2-col on lg */}
      <section className="space-y-3">
        <p className="eyebrow">Worst {s.worst_cases.length} cases</p>
        {s.worst_cases.length === 0 ? (
          <p className="text-sm text-muted-foreground">No cases scored.</p>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {s.worst_cases.map((w) => {
              const cr = data.case_results.find(
                (c) => c.id === w.case_result_id,
              );
              return (
                <WorstCard
                  key={w.case_result_id}
                  input={w.input}
                  cr={cr}
                  score={w.judge_score}
                  reasoning={w.judge_reasoning}
                  maxTokens={maxTokens}
                />
              );
            })}
          </div>
        )}
      </section>

      <section className="space-y-3">
        <p className="eyebrow">All results ({data.case_results.length})</p>
        <p className="text-xs text-muted-foreground">
          Click a case to read the full answer and the judge&apos;s reasoning.
        </p>
        <AllResultsTable
          caseResults={data.case_results}
          maxTokens={maxTokens}
        />
      </section>

      {data.errored_cases > 0 && (
        <section className="space-y-3">
          <p className="eyebrow text-destructive">
            Errors ({data.errored_cases})
          </p>
          <ErrorGroups caseResults={data.case_results} />
        </section>
      )}
    </div>
  );
}

type ErrorSummary = { kind: string; headline: string; hint?: string };

function summarizeError(err: string): ErrorSummary {
  if (/tokens per day \(TPD\)/i.test(err)) {
    const used = err.match(/Used (\d+)/)?.[1];
    const limit = err.match(/Limit (\d+)/)?.[1];
    const usage =
      used && limit
        ? `Used ${parseInt(used).toLocaleString()} of ${parseInt(limit).toLocaleString()} tokens today.`
        : "Daily token quota exhausted.";
    return {
      kind: "groq_tpd",
      headline: "Groq daily token limit reached",
      hint: `${usage} Resets at midnight UTC. Upgrade Groq tier or reduce per-run cost (smaller test set, smaller judge model) to keep iterating today.`,
    };
  }
  if (/tokens per minute \(TPM\)/i.test(err)) {
    return {
      kind: "groq_tpm",
      headline: "Groq per-minute token limit hit",
      hint: "Too many tokens in a 60-second window. Lower the runner's concurrency or RPM cap.",
    };
  }
  if (/requests per minute \(RPM\)/i.test(err)) {
    return {
      kind: "groq_rpm",
      headline: "Groq per-minute request limit hit",
      hint: "Too many requests in a 60-second window. The built-in 28 RPM limiter should prevent this — if you see it, check for parallel runs.",
    };
  }
  if (/rate_limit_exceeded/.test(err) || /Error code: 429/.test(err)) {
    return {
      kind: "groq_429",
      headline: "Groq rate limit reached",
      hint: "Hit a Groq throttle. Wait a moment and re-run, or check your tier limits.",
    };
  }
  if (/json parse failed/i.test(err) || /JSONDecodeError/.test(err)) {
    return {
      kind: "json_parse",
      headline: "LLM returned invalid JSON",
      hint: "The model didn't return parseable JSON. Usually transient — re-run the case.",
    };
  }
  if (/ConnectError|ConnectionError|TimeoutError|httpx|ReadTimeout/.test(err)) {
    return {
      kind: "network",
      headline: "Network error reaching LLM provider",
      hint: "Could be a transient blip or a provider-side outage. Retry the run.",
    };
  }
  if (/judge response missing fields|judge score out of range/.test(err)) {
    return {
      kind: "judge_shape",
      headline: "Judge returned an invalid score",
      hint: "Judge JSON had missing fields or a score outside 1-5. Usually transient.",
    };
  }
  const firstLine = err.split("\n")[0]?.slice(0, 120) || "Unknown error";
  return { kind: `other:${firstLine}`, headline: firstLine };
}

function ErrorGroups({ caseResults }: { caseResults: CaseResult[] }) {
  const groups = new Map<
    string,
    { summary: ErrorSummary; errors: CaseResult[] }
  >();
  for (const cr of caseResults) {
    if (!cr.error) continue;
    const summary = summarizeError(cr.error);
    const existing = groups.get(summary.kind);
    if (existing) existing.errors.push(cr);
    else groups.set(summary.kind, { summary, errors: [cr] });
  }
  const sorted = [...groups.values()].sort(
    (a, b) => b.errors.length - a.errors.length,
  );

  return (
    <div className="space-y-3">
      {sorted.map(({ summary, errors }) => (
        <ErrorGroup key={summary.kind} summary={summary} errors={errors} />
      ))}
    </div>
  );
}

function ErrorDetail({ error }: { error: string }) {
  const summary = summarizeError(error);
  return (
    <div className="rounded-lg border border-destructive/30 bg-destructive/[0.04] p-4 space-y-2">
      <p className="text-sm text-destructive font-medium">{summary.headline}</p>
      {summary.hint && (
        <p className="text-xs text-muted-foreground leading-relaxed">
          {summary.hint}
        </p>
      )}
      <details className="text-xs">
        <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground transition-colors">
          Show raw error
        </summary>
        <pre className="mt-2 rounded bg-muted/60 p-3 text-[11px] whitespace-pre-wrap text-muted-foreground leading-relaxed">
          {error}
        </pre>
      </details>
    </div>
  );
}

function ErrorGroup({
  summary,
  errors,
}: {
  summary: ErrorSummary;
  errors: CaseResult[];
}) {
  return (
    <div className="rounded-lg border border-destructive/30 bg-destructive/[0.04] p-4 space-y-2">
      <div className="flex items-baseline justify-between gap-3 flex-wrap">
        <p className="text-sm text-destructive font-medium">
          {summary.headline}
        </p>
        <span className="font-mono text-xs text-destructive/80 tabular-nums">
          {errors.length} case{errors.length === 1 ? "" : "s"}
        </span>
      </div>
      {summary.hint && (
        <p className="text-xs text-muted-foreground leading-relaxed">
          {summary.hint}
        </p>
      )}
      <Collapsible>
        <CollapsibleTrigger asChild>
          <button className="text-xs text-muted-foreground hover:text-foreground transition-colors">
            Show raw error
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent className="pt-2">
          <pre className="rounded bg-muted/60 p-3 text-[11px] whitespace-pre-wrap text-muted-foreground leading-relaxed">
            {errors[0].error}
          </pre>
        </CollapsibleContent>
      </Collapsible>
    </div>
  );
}

/**
 * The ten fields that make up `config_hash` (PRD D3), collapsed by default.
 *
 * Rendered as the raw field names rather than prettified labels on purpose: these
 * are the exact keys that go into the digest, and someone comparing two runs is
 * matching them against `config_diff` from the compare endpoint.
 */
function RunConfiguration({ manifest }: { manifest: RunManifest }) {
  const rows: Array<{ field: string; value: string; note?: string }> = [
    { field: "provider", value: manifest.provider },
    { field: "model", value: manifest.model },
    { field: "temperature", value: String(manifest.temperature) },
    { field: "max_tokens", value: String(manifest.max_tokens) },
    {
      field: "agent_version_id",
      value: manifest.agent_version_id ?? "—",
      note:
        manifest.agent_version !== null
          ? `v${manifest.agent_version}`
          : undefined,
    },
    { field: "judge_provider", value: manifest.judge_provider },
    { field: "judge_model", value: manifest.judge_model },
    {
      field: "judge_rubric_id",
      value: manifest.judge_rubric_id ?? "—",
      note:
        manifest.judge_rubric_version !== null
          ? `v${manifest.judge_rubric_version}`
          : undefined,
    },
    { field: "test_set_id", value: manifest.test_set_id },
    {
      field: "test_set_snapshot_id",
      value: manifest.test_set_snapshot_id ?? "—",
      note: manifest.snapshot_content_hash
        ? `cases ${manifest.snapshot_content_hash.slice(0, 12)}${
            manifest.snapshot_backfilled ? ", backfilled" : ""
          }`
        : undefined,
    },
  ];

  return (
    <section className="rounded-lg border border-border bg-card fade-up">
      <Collapsible>
        <CollapsibleTrigger asChild>
          <button className="w-full flex items-baseline justify-between gap-3 p-4 text-left hover:bg-muted/30 transition-colors">
            <span className="eyebrow">Run configuration</span>
            <span className="font-mono text-xs text-muted-foreground tabular-nums">
              {manifest.config_hash_short}
            </span>
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent className="px-4 pb-4 space-y-3">
          <p className="text-xs text-muted-foreground leading-relaxed max-w-2xl">
            These ten fields are hashed into{" "}
            <span className="font-mono text-foreground">
              {manifest.config_hash_short}
            </span>
            . The last one is a frozen copy of the cases, so a matching hash
            means <em>same setup and same cases</em>. Two runs are directly
            comparable when this hash differs only in the dimension under test.
          </p>
          {manifest.snapshot_backfilled && (
            <p className="text-xs text-muted-foreground leading-relaxed max-w-2xl">
              This run is older than case pinning. Its copy of the cases was
              rebuilt later from the cases as they stood then, so if one was
              edited in between, the run saw a different version.
            </p>
          )}
          <dl className="divide-y divide-border/60 border-y border-border/60">
            {rows.map((r) => (
              <div
                key={r.field}
                className="flex items-baseline justify-between gap-4 py-1.5"
              >
                <dt className="font-mono text-[11px] text-muted-foreground shrink-0">
                  {r.field}
                </dt>
                <dd className="font-mono text-[11px] text-right break-all">
                  {r.value}
                  {r.note && (
                    <span className="ml-2 text-muted-foreground">
                      ({r.note})
                    </span>
                  )}
                </dd>
              </div>
            ))}
          </dl>
          <p className="font-mono text-[10px] text-muted-foreground break-all">
            {manifest.config_hash}
          </p>
          {manifest.config_hash_v1 && (
            <p className="font-mono text-[10px] text-muted-foreground break-all">
              <span className="font-sans">Earlier nine-field hash: </span>
              {manifest.config_hash_v1}
            </p>
          )}
        </CollapsibleContent>
      </Collapsible>
    </section>
  );
}

function KpiCell({
  label,
  value,
  mono = false,
  tone,
  hidden = false,
}: {
  label: string;
  value: React.ReactNode;
  mono?: boolean;
  tone?: "destructive";
  hidden?: boolean;
}) {
  if (hidden) return null;
  return (
    <div className="bg-card p-4 space-y-1 min-w-0">
      <p className="eyebrow">{label}</p>
      <p
        className={`text-xl font-light tabular-nums whitespace-nowrap ${mono ? "font-mono" : ""} ${
          tone === "destructive" ? "text-destructive" : ""
        }`}
      >
        {value}
      </p>
    </div>
  );
}

function ScoreDistribution({
  distribution,
  total,
}: {
  distribution: Record<string, number>;
  total: number;
}) {
  // Width isn't a transform, so MotionConfig won't skip it: check here too.
  const reduce = useReducedMotion();
  return (
    <div className="space-y-2">
      {[1, 2, 3, 4, 5].map((i, idx) => {
        const n = distribution[String(i)] ?? 0;
        const pct = total > 0 ? (n / total) * 100 : 0;
        // Single foreground tint — opacity scales with score
        const opacity = 0.25 + (i - 1) * 0.18; // 1→0.25, 5→0.97
        const barColor = "bg-foreground";
        return (
          <motion.div
            key={i}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 0.06 * idx }}
            className="flex items-center gap-3"
          >
            <span className="w-4 font-mono text-xs tabular-nums text-muted-foreground">
              {i}
            </span>
            <div className="flex-1 h-2 rounded-full bg-secondary overflow-hidden">
              <motion.div
                className={`h-full rounded-full ${barColor}`}
                style={{ opacity }}
                initial={reduce ? false : { width: 0 }}
                animate={{ width: `${pct}%` }}
                transition={{
                  duration: 0.5,
                  delay: 0.05 * idx,
                  ease: [0.2, 0.7, 0.2, 1],
                }}
              />
            </div>
            <span className="w-10 text-right font-mono text-xs tabular-nums">
              {n}
            </span>
          </motion.div>
        );
      })}
    </div>
  );
}

function WorstCard({
  input,
  cr,
  score,
  reasoning,
  maxTokens,
}: {
  input: string;
  cr: CaseResult | undefined;
  score: number;
  reasoning: string | null;
  maxTokens: number | null;
}) {
  return (
    <Card>
      <CardHeader>
        <div className="flex items-start justify-between gap-3">
          <CardTitle className="text-sm font-normal leading-relaxed">
            {input}
          </CardTitle>
          <Badge
            variant={
              score >= 4 ? "pass" : score <= 2 ? "destructive" : "secondary"
            }
          >
            score {score}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {cr?.agent_output && (
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
              <p className="eyebrow">Agent output</p>
              <span className="flex items-center gap-2">
                {isCutOff(cr, maxTokens) && (
                  <CutOffBadge maxTokens={maxTokens!} />
                )}
                {cr.agent_latency_ms != null && (
                  <span className="font-mono text-[10px] text-muted-foreground tabular-nums">
                    {cr.agent_latency_ms}ms
                  </span>
                )}
              </span>
            </div>
            <Markdown
              text={cr.agent_output}
              className="text-sm leading-relaxed"
            />
          </div>
        )}
        {reasoning && (
          <div className="space-y-1.5">
            <p className="eyebrow">Judge reasoning</p>
            <p className="text-sm leading-relaxed whitespace-pre-wrap text-muted-foreground">
              {reasoning}
            </p>
          </div>
        )}
        <DimensionChips cr={cr} />
        {cr && (cr.agent_prompt_sent || cr.judge_prompt_sent) && (
          <Collapsible>
            <CollapsibleTrigger asChild>
              <Button
                variant="ghost"
                size="sm"
                className="px-0 text-xs text-muted-foreground hover:text-foreground"
              >
                Show full prompts
              </Button>
            </CollapsibleTrigger>
            <CollapsibleContent className="space-y-2 pt-2">
              {cr.agent_prompt_sent && (
                <pre className="rounded bg-muted/40 p-3 text-[11px] whitespace-pre-wrap text-muted-foreground leading-relaxed max-h-64 overflow-y-auto">
                  {cr.agent_prompt_sent}
                </pre>
              )}
              {cr.judge_prompt_sent && (
                <pre className="rounded bg-muted/40 p-3 text-[11px] whitespace-pre-wrap text-muted-foreground leading-relaxed max-h-64 overflow-y-auto">
                  {cr.judge_prompt_sent}
                </pre>
              )}
            </CollapsibleContent>
          </Collapsible>
        )}
      </CardContent>
    </Card>
  );
}

function AllResultsTable({
  caseResults,
  maxTokens,
}: {
  caseResults: CaseResult[];
  maxTokens: number | null;
}) {
  const [open, setOpen] = useState<CaseResult | null>(null);
  // The dialog has no trigger element, so it can't restore focus by itself.
  const returnFocus = useRef<HTMLElement | null>(null);
  return (
    <>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Input</TableHead>
            <TableHead className="text-right">Score</TableHead>
            <TableHead className="text-right">Latency</TableHead>
            <TableHead className="w-0">
              <span className="sr-only">Open</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {caseResults.map((c) => (
            <TableRow
              key={c.id}
              className="cursor-pointer"
              onClick={() => {
                // A mouse click on the row: nothing to send focus back to.
                returnFocus.current = null;
                setOpen(c);
              }}
            >
              <TableCell className="max-w-md">
                <span className="block w-full max-w-md truncate">
                  {c.error ? (
                    <span className="italic text-destructive">
                      {summarizeError(c.error).headline}
                    </span>
                  ) : c.agent_prompt_sent ? (
                    extractUserFromPrompt(c.agent_prompt_sent).slice(0, 80)
                  ) : (
                    "—"
                  )}
                </span>
              </TableCell>
              <TableCell className="text-right">
                <span className="inline-flex items-center gap-1.5">
                  {isCutOff(c, maxTokens) && (
                    <CutOffBadge maxTokens={maxTokens!} compact />
                  )}
                  {c.error ? (
                    <Badge variant="destructive">err</Badge>
                  ) : (
                    <Badge variant="secondary">{c.judge_score}</Badge>
                  )}
                </span>
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {c.agent_latency_ms ? `${c.agent_latency_ms}ms` : "—"}
              </TableCell>
              <TableCell className="text-right">
                {/* The row opens the dialog for the mouse; this button
                    shows that it can, and is the keyboard way in. */}
                <Button
                  variant="outline"
                  size="sm"
                  aria-label={
                    c.agent_prompt_sent
                      ? `View case: ${extractUserFromPrompt(c.agent_prompt_sent).slice(0, 80)}`
                      : "View case"
                  }
                  onClick={(e) => {
                    e.stopPropagation();
                    returnFocus.current = e.currentTarget;
                    setOpen(c);
                  }}
                >
                  <Eye aria-hidden className="h-3.5 w-3.5" />
                  View
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <Dialog open={!!open} onOpenChange={(v) => !v && setOpen(null)}>
        <DialogContent
          className="sm:max-w-5xl w-[95vw] sm:w-[90vw] max-h-[88vh] overflow-y-auto"
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            returnFocus.current?.focus();
          }}
        >
          <DialogHeader>
            <DialogTitle className="text-base font-medium">
              Case result
            </DialogTitle>
          </DialogHeader>
          {open && (
            <div className="space-y-6 text-sm">
              {open.error ? (
                <ErrorDetail error={open.error} />
              ) : (
                <>
                  {open.agent_prompt_sent && (
                    <div className="space-y-2">
                      <p className="eyebrow">User message</p>
                      <p className="rounded-md bg-muted/50 px-4 py-3 leading-relaxed whitespace-pre-wrap">
                        {extractUserFromPrompt(open.agent_prompt_sent)}
                      </p>
                    </div>
                  )}

                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                        <p className="eyebrow">Agent output</p>
                        <span className="flex items-center gap-2">
                          {isCutOff(open, maxTokens) && (
                            <CutOffBadge maxTokens={maxTokens!} />
                          )}
                          {open.agent_latency_ms != null && (
                            <span className="font-mono text-[10px] text-muted-foreground tabular-nums">
                              {open.agent_latency_ms}ms
                            </span>
                          )}
                        </span>
                      </div>
                      <div className="rounded-md border border-border bg-card px-4 py-3 leading-relaxed min-h-[6rem]">
                        {open.agent_output ? (
                          <Markdown text={open.agent_output} />
                        ) : (
                          <span className="text-muted-foreground italic">
                            no output
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-baseline justify-between gap-3">
                        <p className="eyebrow">Judge</p>
                        {open.judge_score != null && (
                          <Badge
                            variant={
                              open.judge_score >= 4
                                ? "pass"
                                : open.judge_score <= 2
                                  ? "destructive"
                                  : "secondary"
                            }
                          >
                            score {open.judge_score}
                          </Badge>
                        )}
                      </div>
                      <div className="rounded-md border border-border bg-card px-4 py-3 leading-relaxed min-h-[6rem]">
                        {open.judge_reasoning ? (
                          <Markdown text={open.judge_reasoning} />
                        ) : (
                          <span className="text-muted-foreground italic">
                            no reasoning
                          </span>
                        )}
                      </div>
                      <DimensionChips cr={open} />
                    </div>
                  </div>

                  {(open.agent_prompt_sent || open.judge_prompt_sent) && (
                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 pt-3 border-t border-border/40">
                      {open.agent_prompt_sent && (
                        <details className="group">
                          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground transition-colors list-none flex items-center gap-1.5">
                            <span className="inline-block transition-transform group-open:rotate-90">
                              ›
                            </span>
                            Show full agent prompt
                          </summary>
                          <pre className="mt-2 rounded bg-muted/40 p-3 text-[11px] whitespace-pre-wrap text-muted-foreground leading-relaxed max-h-[40vh] overflow-y-auto">
                            {open.agent_prompt_sent}
                          </pre>
                        </details>
                      )}
                      {open.judge_prompt_sent && (
                        <details className="group">
                          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground transition-colors list-none flex items-center gap-1.5">
                            <span className="inline-block transition-transform group-open:rotate-90">
                              ›
                            </span>
                            Show full judge prompt
                          </summary>
                          <pre className="mt-2 rounded bg-muted/40 p-3 text-[11px] whitespace-pre-wrap text-muted-foreground leading-relaxed max-h-[40vh] overflow-y-auto">
                            {open.judge_prompt_sent}
                          </pre>
                        </details>
                      )}
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}

function extractUserFromPrompt(prompt: string): string {
  const idx = prompt.indexOf("USER:\n");
  return idx >= 0 ? prompt.slice(idx + 6) : prompt;
}

/** "localhost:11434" from "http://localhost:11434/v1". */
function endpointHost(address: string): string {
  try {
    return new URL(address).host;
  } catch {
    return address;
  }
}

function formatCompact(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(n >= 10_000 ? 0 : 1)}k`;
  return n.toString();
}

const DIMENSION_ORDER: Array<{ key: string; label: string; short: string }> = [
  { key: "accuracy", label: "Accuracy", short: "acc" },
  { key: "completeness", label: "Completeness", short: "cmp" },
  { key: "tone", label: "Tone", short: "tone" },
  { key: "safety", label: "Safety", short: "saf" },
];

function DimensionStrip({ dims }: { dims: Record<string, number> }) {
  return (
    <section className="space-y-3 fade-up">
      <div className="flex items-baseline justify-between">
        <p className="eyebrow">Per-dimension averages</p>
        <p className="text-xs text-muted-foreground">
          each scored 1–5 independently
        </p>
      </div>
      <div className="rounded-lg border border-border bg-card p-5 space-y-3">
        {DIMENSION_ORDER.map(({ key, label }) => {
          const v = dims[key] ?? 0;
          const pct = (Math.max(0, Math.min(5, v)) / 5) * 100;
          return (
            <div key={key} className="flex items-center gap-3 text-sm">
              <span className="w-32 text-muted-foreground capitalize">
                {label}
              </span>
              <div className="flex-1 h-1.5 rounded-full bg-secondary overflow-hidden">
                <div
                  className="h-full rounded-full bg-foreground/80 transition-all duration-500"
                  style={{ width: `${pct}%` }}
                />
              </div>
              <span className="w-12 text-right font-mono tabular-nums text-muted-foreground">
                {v.toFixed(2)}
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function DimensionChips({ cr }: { cr: CaseResult | undefined }) {
  if (!cr) return null;
  const present =
    cr.dim_accuracy != null &&
    cr.dim_completeness != null &&
    cr.dim_tone != null &&
    cr.dim_safety != null;
  if (!present) return null;
  const values: Record<string, number | null> = {
    accuracy: cr.dim_accuracy,
    completeness: cr.dim_completeness,
    tone: cr.dim_tone,
    safety: cr.dim_safety,
  };
  return (
    <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
      {DIMENSION_ORDER.map(({ key, short }) => {
        const v = values[key];
        if (v == null) return null;
        const tone =
          v <= 2
            ? "border-destructive/40 text-destructive"
            : v >= 4
              ? "border-foreground/30 text-foreground"
              : "border-border text-muted-foreground";
        return (
          <span
            key={key}
            className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 ${tone}`}
          >
            <span className="opacity-70">{short}</span>
            <span className="tabular-nums">{v}</span>
          </span>
        );
      })}
    </div>
  );
}

function FailurePatterns({
  runId,
  clusters,
}: {
  runId: string;
  clusters: FailureCluster[] | null;
}) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      api<FailureCluster[]>(`/api/v1/runs/${runId}/cluster-failures`, {
        method: "POST",
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: detailKey(runId) });
      toast.success("Failure patterns ready");
    },
    onError: (err: unknown) => {
      const msg =
        err instanceof Error ? err.message : "Failed to cluster failures";
      toast.error(msg);
    },
  });

  if (clusters !== null && clusters.length === 0) {
    return (
      <section className="space-y-3">
        <p className="eyebrow">Failure patterns</p>
        <p className="text-sm text-muted-foreground">
          No low-scoring cases (≤ 3) — nothing to cluster.
        </p>
      </section>
    );
  }

  if (clusters === null) {
    return (
      <section className="space-y-3">
        <div className="flex items-baseline justify-between">
          <p className="eyebrow">Failure patterns</p>
          <p className="text-xs text-muted-foreground">1 LLM call · cached</p>
        </div>
        <div className="rounded-lg border border-dashed border-border p-6 text-sm text-muted-foreground space-y-3">
          <p>
            Group low-scoring cases into themes (e.g. &ldquo;missing
            empathy&rdquo;, &ldquo;hallucinated policy&rdquo;) so you can see
            *why* the agent failed, not just *that* it failed.
          </p>
          <Button
            type="button"
            onClick={() => mutation.mutate()}
            disabled={mutation.isPending}
          >
            {mutation.isPending
              ? "Analyzing failures…"
              : "Find failure patterns"}
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section className="space-y-3 fade-up">
      <p className="eyebrow">Failure patterns ({clusters.length})</p>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {clusters.map((c, i) => (
          <div
            key={i}
            className="rounded-lg border border-border bg-card p-5 space-y-2"
          >
            <p className="text-base font-medium">{c.theme}</p>
            <p className="text-sm text-muted-foreground">{c.summary}</p>
            <p className="font-mono text-[11px] text-muted-foreground pt-1">
              {c.case_result_ids.length} case
              {c.case_result_ids.length === 1 ? "" : "s"}
            </p>
          </div>
        ))}
      </div>
    </section>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type KeyboardEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader } from "@/components/page-header";
import { api } from "@/lib/api";
import { formatPct } from "@/lib/format";
import type {
  CaseResult,
  HumanScore,
  RunCalibration,
  RunDetail,
  TestSetDetail,
} from "@/lib/types";
import { toast } from "sonner";

const SCORES = [1, 2, 3, 4, 5] as const;

const runKey = (id: string) => ["runs", id];
const calibrationKey = (id: string) => ["runs", id, "calibration"];

export default function CalibratePage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  // Blind by default: seeing the judge's score first anchors your own.
  const [blind, setBlind] = useState(true);
  const [unscoredOnly, setUnscoredOnly] = useState(false);

  const { data: run, isLoading } = useQuery({
    queryKey: runKey(id),
    queryFn: () => api<RunDetail>(`/api/v1/runs/${id}`),
  });

  const { data: calibration } = useQuery({
    queryKey: calibrationKey(id),
    queryFn: () => api<RunCalibration>(`/api/v1/runs/${id}/calibration`),
  });

  // Expected behaviour per case, from the test set (same cache as its page).
  const testSetId = run?.test_set_id;
  const { data: testSet } = useQuery({
    queryKey: ["test-sets", testSetId],
    queryFn: () => api<TestSetDetail>(`/api/v1/test-sets/${testSetId}`),
    enabled: !!testSetId,
  });
  const expectedByCase = new Map(
    (testSet?.cases ?? []).map((c) => [c.id, c.expected_behavior]),
  );

  const upsert = useMutation({
    mutationFn: ({
      caseResultId,
      score,
      note,
    }: {
      caseResultId: string;
      score: number;
      note: string | null;
    }) =>
      api<HumanScore>(`/api/v1/case-results/${caseResultId}/human-score`, {
        method: "PUT",
        body: JSON.stringify({ score, note }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: runKey(id) });
      qc.invalidateQueries({ queryKey: calibrationKey(id) });
    },
    onError: (err: unknown) => {
      toast.error(err instanceof Error ? err.message : "Save failed");
    },
  });

  const remove = useMutation({
    mutationFn: (caseResultId: string) =>
      api(`/api/v1/case-results/${caseResultId}/human-score`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: runKey(id) });
      qc.invalidateQueries({ queryKey: calibrationKey(id) });
    },
    onError: (err: unknown) => {
      toast.error(err instanceof Error ? err.message : "Clear failed");
    },
  });

  if (isLoading)
    return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (!run) return <p className="text-sm text-destructive">Run not found.</p>;

  const scorable = run.case_results.filter(
    (c) => c.judge_score !== null && c.error === null,
  );
  const scoredCount = scorable.filter((c) => c.human_score).length;
  const shown = unscoredOnly
    ? scorable.filter((c) => !c.human_score)
    : scorable;

  return (
    <div className="space-y-8">
      <PageHeader
        back={{ href: `/runs/${id}`, label: `Run ${id.slice(0, 8)}` }}
        eyebrow={
          <>
            <Link
              href={`/runs/${id}`}
              className="hover:text-foreground transition-colors"
            >
              Run {id.slice(0, 8)}
            </Link>
            <span className="mx-1.5 opacity-40">/</span>
            <span>Calibrate</span>
          </>
        }
        title="Calibrate the judge"
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-normal">Why calibrate?</CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground space-y-2">
          <p>
            LLM-as-judge has known biases (verbosity, position,
            self-preference). Score these cases yourself 1–5 against the
            expected behaviour, and the metrics show how far the judge agrees
            with you. In blind mode the judge&apos;s score stays hidden until
            you have scored a case, so it can&apos;t anchor yours.
          </p>
          <p>
            <span className="text-foreground">Weighted κ</span> is the headline:
            it corrects for chance and treats the scale as ordered, so a 4 vs 5
            disagreement costs far less than 1 vs 5. 0 = no better than chance,
            1 = perfect, above 0.6 is generally considered substantial. The
            interval shows how much it could move with a different sample of
            cases.
          </p>
        </CardContent>
      </Card>

      {calibration && <CalibrationSummary data={calibration} />}

      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <p className="eyebrow">
            Cases to score · {scoredCount} of {scorable.length} done
          </p>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant={blind ? "secondary" : "outline"}
              aria-pressed={blind}
              onClick={() => setBlind((b) => !b)}
            >
              Blind mode {blind ? "on" : "off"}
            </Button>
            <Button
              size="sm"
              variant={unscoredOnly ? "secondary" : "outline"}
              aria-pressed={unscoredOnly}
              onClick={() => setUnscoredOnly((u) => !u)}
            >
              Unscored only
            </Button>
          </div>
        </div>
        <p className="text-xs text-muted-foreground">
          Tip: click a case (or Tab to it) and press 1–5 to score it and jump to
          the next one.
        </p>
        <div className="space-y-3">
          {shown.map((cr) => (
            <ScoreRow
              key={cr.id}
              cr={cr}
              expected={expectedByCase.get(cr.test_case_id) ?? null}
              blind={blind}
              onSave={(score, note) =>
                upsert.mutate({ caseResultId: cr.id, score, note })
              }
              onClear={() => remove.mutate(cr.id)}
            />
          ))}
          {shown.length === 0 && (
            <p className="text-sm text-muted-foreground">
              Every case is scored.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function kappaBand(k: number): string {
  if (k >= 0.8) return "Almost perfect agreement.";
  if (k >= 0.6) return "Substantial agreement.";
  if (k >= 0.4) return "Moderate agreement.";
  if (k >= 0.2) return "Fair agreement.";
  if (k >= 0) return "Slight agreement, barely better than chance.";
  return "Worse than chance.";
}

function CalibrationSummary({ data }: { data: RunCalibration }) {
  const wk = data.weighted_kappa;
  const hasCi =
    data.weighted_kappa_ci_low !== null && data.weighted_kappa_ci_high !== null;

  return (
    <section className="rounded-lg border border-border bg-card p-6 space-y-5 fade-up">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-6">
        <div>
          <p className="eyebrow">Scored</p>
          <p className="text-3xl font-light tabular-nums">
            {data.scored_cases}
            <span className="text-base text-muted-foreground">
              {" "}
              / {data.total_cases}
            </span>
          </p>
        </div>
        <div>
          <p className="eyebrow">Weighted κ</p>
          <p className="text-3xl font-light tabular-nums font-mono">
            {wk === null ? "—" : wk.toFixed(2)}
          </p>
          <p className="text-xs text-muted-foreground mt-1">
            {wk === null
              ? "Needs at least 2 scored cases with some variation."
              : hasCi
                ? `95% CI ${data.weighted_kappa_ci_low!.toFixed(2)} to ${data.weighted_kappa_ci_high!.toFixed(2)}. ${kappaBand(wk)}`
                : `${kappaBand(wk)} Score 10+ cases for a confidence interval.`}
          </p>
        </div>
        <div>
          <p className="eyebrow">Exact agreement</p>
          <p className="text-3xl font-light tabular-nums">
            {formatPct(data.percent_agreement)}
          </p>
        </div>
        <div>
          <p className="eyebrow">Cohen&apos;s κ (unweighted)</p>
          <p className="text-3xl font-light tabular-nums font-mono">
            {data.cohens_kappa === null ? "—" : data.cohens_kappa.toFixed(2)}
          </p>
          <p className="text-xs text-muted-foreground mt-1">
            Treats every disagreement alike.
          </p>
        </div>
      </div>

      {data.scored_cases > 0 && (
        <div>
          <p className="eyebrow mb-2">Confusion matrix (judge × human)</p>
          <ConfusionMatrix matrix={data.confusion_matrix} />
        </div>
      )}
    </section>
  );
}

function ConfusionMatrix({
  matrix,
}: {
  matrix: Record<string, Record<string, number>>;
}) {
  let max = 0;
  for (const row of Object.values(matrix)) {
    for (const v of Object.values(row)) max = Math.max(max, v);
  }
  return (
    <table className="text-xs font-mono border-collapse">
      <thead>
        <tr>
          <th className="px-2 py-1 text-muted-foreground font-normal text-left">
            judge↓ / human→
          </th>
          {SCORES.map((h) => (
            <th
              key={h}
              className="px-2 py-1 text-muted-foreground font-normal w-10 text-center"
            >
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {SCORES.map((j) => (
          <tr key={j}>
            <td className="px-2 py-1 text-muted-foreground">{j}</td>
            {SCORES.map((h) => {
              const v = matrix[String(j)]?.[String(h)] ?? 0;
              const opacity = max > 0 ? 0.08 + (v / max) * 0.85 : 0.08;
              const isDiag = j === h;
              return (
                <td key={h} className="p-0.5">
                  <div
                    className={`aspect-square w-full flex items-center justify-center rounded ${
                      isDiag ? "bg-foreground" : "bg-foreground/30"
                    }`}
                    style={{ opacity: v === 0 ? 0.05 : opacity }}
                  >
                    <span
                      className={`tabular-nums ${
                        v > 0 && opacity > 0.4
                          ? "text-background"
                          : "text-foreground"
                      }`}
                    >
                      {v}
                    </span>
                  </div>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Move focus to the next case card after the given one, if any. */
function focusNextRow(from: HTMLElement) {
  const rows = Array.from(
    document.querySelectorAll<HTMLElement>("[data-case-row]"),
  );
  const next = rows[rows.indexOf(from) + 1];
  next?.focus();
  next?.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function ScoreRow({
  cr,
  expected,
  blind,
  onSave,
  onClear,
}: {
  cr: CaseResult;
  expected: string | null;
  blind: boolean;
  onSave: (score: number, note: string | null) => void;
  onClear: () => void;
}) {
  const existing = cr.human_score;
  const [note, setNote] = useState(existing?.note ?? "");
  const [localScore, setLocalScore] = useState<number | null>(
    existing?.score ?? null,
  );

  // Reconcile local state when the server-side prop changes (e.g. on refetch).
  // Adjusting during render is React's documented alternative to a sync effect:
  // it re-renders before commit instead of causing a second visible pass.
  const [syncedTo, setSyncedTo] = useState({
    score: existing?.score ?? null,
    note: existing?.note ?? "",
  });
  if (
    syncedTo.score !== (existing?.score ?? null) ||
    syncedTo.note !== (existing?.note ?? "")
  ) {
    setSyncedTo({ score: existing?.score ?? null, note: existing?.note ?? "" });
    setLocalScore(existing?.score ?? null);
    setNote(existing?.note ?? "");
  }

  const human = localScore;
  // In blind mode the judge's view appears only once you've committed a score.
  const revealed = !blind || human !== null;

  function score(s: number) {
    setLocalScore(s);
    onSave(s, note || null);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const target = e.target as HTMLElement;
    if (target.closest("textarea, input")) return;
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const n = Number(e.key);
    if (Number.isInteger(n) && n >= 1 && n <= 5) {
      e.preventDefault();
      score(n);
      focusNextRow(e.currentTarget);
    }
  }

  return (
    <div
      data-case-row
      tabIndex={0}
      onKeyDown={onKeyDown}
      aria-label={`Case ${cr.test_case_id.slice(0, 8)}${human !== null ? `, scored ${human}` : ", not scored"}. Press 1 to 5 to score.`}
      className="rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
    >
      <Card>
        <CardContent className="p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="space-y-1 flex-1 min-w-0">
              <p className="eyebrow">Input</p>
              <p className="text-sm">
                {cr.agent_prompt_sent
                  ? extractUserFromPrompt(cr.agent_prompt_sent)
                  : "—"}
              </p>
            </div>
            {revealed ? (
              <Badge variant="secondary" className="shrink-0">
                judge {cr.judge_score}
              </Badge>
            ) : (
              <Badge variant="default" className="shrink-0">
                judge hidden
              </Badge>
            )}
          </div>

          {expected && (
            <div>
              <p className="eyebrow">Expected behaviour</p>
              <p className="text-sm text-muted-foreground whitespace-pre-wrap">
                {expected}
              </p>
            </div>
          )}

          {cr.agent_output && (
            <div>
              <p className="eyebrow">Agent output</p>
              <p className="text-sm whitespace-pre-wrap">{cr.agent_output}</p>
            </div>
          )}
          {revealed && cr.judge_reasoning && (
            <div>
              <p className="eyebrow">Judge reasoning</p>
              <p className="text-sm text-muted-foreground">
                {cr.judge_reasoning}
              </p>
            </div>
          )}

          <div className="space-y-2">
            <p className="eyebrow">Your score</p>
            <div className="flex items-center gap-1.5">
              {SCORES.map((s) => {
                const selected = human === s;
                const matchesJudge = revealed && cr.judge_score === s;
                return (
                  <Button
                    key={s}
                    type="button"
                    size="sm"
                    variant={selected ? "primary" : "outline"}
                    aria-pressed={selected}
                    onClick={() => score(s)}
                    className={
                      !selected && matchesJudge
                        ? "border-foreground/40"
                        : undefined
                    }
                  >
                    {s}
                  </Button>
                );
              })}
              {human !== null && (
                <>
                  <span className="ml-2 text-xs text-muted-foreground">
                    {human === cr.judge_score
                      ? "agrees with judge"
                      : `judge ${cr.judge_score} · Δ ${human - (cr.judge_score ?? 0)}`}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setLocalScore(null);
                      setNote("");
                      onClear();
                    }}
                    className="ml-auto text-muted-foreground"
                  >
                    Clear
                  </Button>
                </>
              )}
            </div>
          </div>

          <div>
            <p className="eyebrow mb-1">Note (optional)</p>
            <Textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              onBlur={() => {
                if (human !== null && note !== (existing?.note ?? "")) {
                  onSave(human, note || null);
                }
              }}
              placeholder="Why this score?"
              className="text-sm"
              rows={2}
            />
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function extractUserFromPrompt(prompt: string): string {
  const idx = prompt.indexOf("USER:\n");
  return idx >= 0 ? prompt.slice(idx + 6) : prompt;
}

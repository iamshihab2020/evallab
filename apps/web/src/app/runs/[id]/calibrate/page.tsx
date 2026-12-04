"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useRef, useState, type KeyboardEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { CutOffBadge } from "@/components/cut-off-badge";
import { Markdown } from "@/components/markdown";
import { PageHeader } from "@/components/page-header";
import { DetailSkeleton } from "@/components/skeleton";
import { QueryError } from "@/components/query-error";
import { api } from "@/lib/api";
import { isCutOff } from "@/lib/cut-off";
import { formatPct } from "@/lib/format";
import { modelName } from "@/lib/models";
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

  const runQuery = useQuery({
    queryKey: runKey(id),
    queryFn: () => api<RunDetail>(`/api/v1/runs/${id}`),
  });
  const run = runQuery.data;

  const calibrationQuery = useQuery({
    queryKey: calibrationKey(id),
    queryFn: () => api<RunCalibration>(`/api/v1/runs/${id}/calibration`),
  });
  const calibration = calibrationQuery.data;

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

  // After a save or a clear, refetch everything that counts human scores: this
  // run and its calibration (both under ["runs", id]) and the studies, whose
  // pages show "N of M scored".
  function refreshAfterSave() {
    qc.invalidateQueries({ queryKey: runKey(id) });
    qc.invalidateQueries({ queryKey: ["studies"] });
  }

  if (runQuery.isLoading) return <DetailSkeleton />;
  if (!run)
    return (
      <QueryError
        error={runQuery.error ?? new Error("No data returned")}
        what="run"
        onRetry={() => runQuery.refetch()}
      />
    );

  // Every case with an agent output, as the study counts them, including the
  // ones where the judge call failed: a human can still score those.
  const scorable = run.case_results.filter((c) => c.agent_output !== null);
  const scoredCount = scorable.filter((c) => c.human_score).length;
  const shown = unscoredOnly
    ? scorable.filter((c) => !c.human_score)
    : scorable;
  const maxTokens = run.manifest?.max_tokens ?? null;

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
        blurb={
          <>
            Judge{" "}
            <span className="font-mono">{modelName(run.judge_model)}</span> ·{" "}
            {run.test_set_name} · {run.agent_name}
            {run.agent_version != null && ` v${run.agent_version}`}
          </>
        }
      />

      {run.source_run_id && (
        <div
          role="note"
          className="rounded-lg border border-foreground/20 bg-foreground/[0.04] p-4 text-sm"
        >
          <p>
            <span className="font-medium">This run is a re-judge</span> of run{" "}
            <Link
              href={`/runs/${run.source_run_id}/calibrate`}
              className="lime-underline font-mono"
            >
              {run.source_run_id.slice(0, 8)}
            </Link>
            . Scores you enter here are stored on the re-judge&apos;s rows; a
            study uses them only for outputs that have no score on the original
            run.
          </p>
        </div>
      )}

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
            you pick a score, so it can&apos;t anchor your first one. A score
            you change after seeing the judge&apos;s is counted as changed.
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

      {/* The stats failing to load shouldn't stop the scoring below. */}
      {calibration ? (
        <CalibrationSummary data={calibration} outputs={scorable.length} />
      ) : (
        calibrationQuery.error && (
          <QueryError
            error={calibrationQuery.error}
            what="agreement stats"
            onRetry={() => calibrationQuery.refetch()}
          />
        )
      )}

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
              cutOffAt={isCutOff(cr, maxTokens) ? maxTokens : null}
              onSettled={refreshAfterSave}
            />
          ))}
          {shown.length === 0 && (
            <p className="text-sm text-muted-foreground">
              {scorable.length === 0
                ? "No case has an agent output to score."
                : "Every case is scored."}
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

function CalibrationSummary({
  data,
  outputs,
}: {
  data: RunCalibration;
  /** Cases listed below (every agent output), so both counts share a base. */
  outputs: number;
}) {
  const wk = data.weighted_kappa;
  const hasCi =
    data.weighted_kappa_ci_low !== null && data.weighted_kappa_ci_high !== null;
  // Before the first score, 0% agreement would be a claim; there is no data yet.
  const none = data.scored_cases === 0;

  return (
    <section className="rounded-lg border border-border bg-card p-6 space-y-5 fade-up">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-6">
        <div>
          <p className="eyebrow">Scored by you and the judge</p>
          <p className="text-3xl font-light tabular-nums">
            {data.scored_cases}
            <span className="text-base text-muted-foreground">
              {" "}
              / {outputs}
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
            {none ? "—" : formatPct(data.percent_agreement)}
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

      {!none && (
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

/** A case's human score as the server holds it; a null score means none. */
type Saved = { score: number | null; note: string };

const sameSaved = (a: Saved, b: Saved) =>
  a.score === b.score && a.note === b.note;

/** Writes one value to the server: a score is PUT, a cleared score DELETEd. */
async function persist(caseResultId: string, next: Saved): Promise<Saved> {
  const url = `/api/v1/case-results/${caseResultId}/human-score`;
  if (next.score === null) {
    await api(url, { method: "DELETE" });
    return { score: null, note: "" };
  }
  const saved = await api<HumanScore>(url, {
    method: "PUT",
    body: JSON.stringify({ score: next.score, note: next.note || null }),
  });
  return { score: saved.score, note: saved.note ?? "" };
}

/**
 * Saves one case's human score so the last click wins. Firing a request per
 * click let two quick clicks race, and the server could keep the earlier one.
 * Here at most one request per case is in flight: clicks made meanwhile only
 * replace the queued value, which is sent once the in-flight request settles,
 * and only if it differs from what the server then holds.
 *
 * `onDone` runs when nothing is left to send, with the last value the server
 * confirmed and whether the last request failed.
 */
function useLastClickWins(
  caseResultId: string,
  initial: Saved,
  onDone: (confirmed: Saved, failed: boolean) => void,
) {
  const confirmed = useRef(initial);
  const inFlight = useRef(false);
  const queued = useRef<Saved | null>(null);
  const [saving, setSaving] = useState(false);

  async function send(next: Saved): Promise<void> {
    inFlight.current = true;
    setSaving(true);
    let failed = false;
    try {
      confirmed.current = await persist(caseResultId, next);
    } catch (err) {
      failed = true;
      toast.error(err instanceof Error ? err.message : "Save failed");
    }
    inFlight.current = false;
    const wanted = queued.current;
    queued.current = null;
    if (wanted && !sameSaved(wanted, confirmed.current)) return send(wanted);
    setSaving(false);
    onDone(confirmed.current, failed);
  }

  function save(next: Saved) {
    if (inFlight.current) {
      queued.current = next; // only the latest click waits
      return;
    }
    // Don't re-send what the server already holds: every re-save counts as an
    // edit in a study's audit. After a failed save the screen shows the old
    // value again, so clicking the wanted score retries.
    if (sameSaved(next, confirmed.current)) return;
    void send(next);
  }

  return { save, saving };
}

function ScoreRow({
  cr,
  expected,
  blind,
  cutOffAt,
  onSettled,
}: {
  cr: CaseResult;
  expected: string | null;
  blind: boolean;
  /** The token limit this reply ran into, or null when it wasn't cut off. */
  cutOffAt: number | null;
  /** Called when this case's saves have settled, to refetch the counts. */
  onSettled: () => void;
}) {
  const server: Saved = {
    score: cr.human_score?.score ?? null,
    note: cr.human_score?.note ?? "",
  };
  const [localScore, setLocalScore] = useState(server.score);
  const [note, setNote] = useState(server.note);
  const [noteFocused, setNoteFocused] = useState(false);
  const noteRef = useRef<HTMLTextAreaElement>(null);

  const { save, saving } = useLastClickWins(
    cr.id,
    server,
    (confirmed, failed) => {
      if (failed) {
        // A failed save must not look saved: show what the server still has.
        setLocalScore(confirmed.score);
        // Except in a note someone is typing right now; keep their words.
        if (document.activeElement !== noteRef.current) setNote(confirmed.note);
      }
      onSettled();
    },
  );

  // Take in server changes (the refetch after a save) during render, React's
  // documented alternative to a sync effect. Two guards: a score whose save is
  // still on its way is not undone, and a note being typed in, or with edits
  // the server hasn't seen, is not wiped.
  const [syncedTo, setSyncedTo] = useState(server);
  if (!sameSaved(syncedTo, server)) {
    setSyncedTo(server);
    if (!saving) setLocalScore(server.score);
    if (!noteFocused && note === syncedTo.note) setNote(server.note);
  }

  const human = localScore;
  // null when the judge call failed: there is no judge score to show or hide.
  const judge = cr.judge_score;
  // In blind mode the judge's view appears only once you've committed a score.
  const revealed = !blind || human !== null;

  function score(s: number) {
    setLocalScore(s);
    save({ score: s, note });
  }

  function clear() {
    setLocalScore(null);
    setNote("");
    save({ score: null, note: "" });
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
            {judge === null ? (
              <Badge
                variant="destructive"
                className="shrink-0"
                title="The judge call failed for this case, so there is no judge score to compare with. Your score still counts in the study."
              >
                judge score unavailable
              </Badge>
            ) : revealed ? (
              <Badge variant="secondary" className="shrink-0">
                judge {judge}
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
              <Markdown
                text={expected}
                className="text-sm text-muted-foreground"
              />
            </div>
          )}

          {cr.agent_output && (
            <div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="eyebrow">Agent output</p>
                {cutOffAt !== null && <CutOffBadge maxTokens={cutOffAt} />}
              </div>
              <Markdown text={cr.agent_output} className="text-sm" />
            </div>
          )}
          {revealed && cr.judge_reasoning && (
            <div>
              <p className="eyebrow">Judge reasoning</p>
              <Markdown
                text={cr.judge_reasoning}
                className="text-sm text-muted-foreground"
              />
            </div>
          )}

          <div className="space-y-2">
            <p className="eyebrow">Your score</p>
            <div className="flex flex-wrap items-center gap-1.5">
              <div
                role="group"
                aria-label="Your score, 1 to 5"
                className="flex items-center gap-1.5"
              >
                {SCORES.map((s) => {
                  const selected = human === s;
                  const matchesJudge = revealed && judge === s;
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
              </div>
              {saving && (
                <span className="ml-2 text-xs text-muted-foreground">
                  Saving…
                </span>
              )}
              {human !== null && (
                <>
                  <span className="ml-2 text-xs text-muted-foreground">
                    {judge === null
                      ? "no judge score to compare"
                      : human === judge
                        ? "agrees with judge"
                        : `judge ${judge} · Δ ${human - judge}`}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={clear}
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
              ref={noteRef}
              aria-label="Note on your score (optional)"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              onFocus={() => setNoteFocused(true)}
              onBlur={() => {
                setNoteFocused(false);
                // A note is stored with its score, so it needs one to save.
                if (human !== null) save({ score: human, note });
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

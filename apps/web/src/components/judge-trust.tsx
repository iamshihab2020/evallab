"use client";

import { useQuery } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import Link from "next/link";

import { SwapVerdictBadge } from "@/components/swap-verdict";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatPct, formatSigned } from "@/lib/format";
import type {
  Swap,
  SwapJudgeTrust,
  SwapVerdict,
  TrustInterval,
} from "@/lib/types";

/** The judge against human labels, read live (judge_trust.py). */
export function useJudgeTrust(swapId: string) {
  return useQuery({
    queryKey: ["swaps", swapId, "judge-trust"],
    queryFn: () => api<SwapJudgeTrust>(`/api/v1/swaps/${swapId}/judge-trust`),
  });
}

/**
 * The verdict badge, or "Verdict withheld" when the judge has not been shown
 * to agree with a human. Withheld is how the verdict is shown, not a verdict:
 * the stored one is named beside it.
 */
export function VerdictState({
  verdict,
  trust,
  failed,
}: {
  verdict: SwapVerdict;
  trust: SwapJudgeTrust | undefined;
  failed: boolean;
}) {
  const big = "text-sm px-2.5 py-0.5";
  if (failed) {
    return (
      <>
        <SwapVerdictBadge verdict={verdict} className={big} />
        <span className="text-sm text-muted-foreground">
          The judge could not be checked against human labels.
        </span>
      </>
    );
  }
  if (!trust) {
    return (
      <Badge variant="pending" className={big}>
        Checking the judge…
      </Badge>
    );
  }
  if (trust.gate === "open") {
    return <SwapVerdictBadge verdict={verdict} className={big} />;
  }
  return (
    <>
      <Badge variant="outline" className={big}>
        Verdict withheld
      </Badge>
      <span className="text-sm text-muted-foreground">
        on the judge&apos;s scores alone:{" "}
        <SwapVerdictBadge verdict={verdict} className="align-middle" />
      </span>
    </>
  );
}

const rate = (v: number | null) => (v === null ? "—" : formatPct(v));
const kappa = (v: number | null) => (v === null ? "—" : v.toFixed(2));

/** "[61.0%, 72.1%]", or nothing when there is no interval. */
function Bounds({
  i,
  show,
}: {
  i: TrustInterval;
  show: (v: number | null) => string;
}) {
  if (i.low === null || i.high === null) return null;
  return (
    <span className="text-muted-foreground">
      {" "}
      [{show(i.low)}, {show(i.high)}]
    </span>
  );
}

const points = (v: number | null) =>
  v === null ? "—" : `${formatSigned(v)} pts`;
const bound = (v: number | null) =>
  v === null ? "—" : v < 0 ? `−${Math.abs(v).toFixed(1)}` : v.toFixed(1);

function CalibrateLinks({ swap }: { swap: Swap }) {
  return (
    <span className="inline-flex flex-wrap gap-x-4 gap-y-1">
      <Link
        href={`/runs/${swap.baseline_run_id}/calibrate`}
        className="lime-underline"
      >
        Label the baseline&apos;s outputs
      </Link>
      <Link
        href={`/runs/${swap.candidate_run_id}/calibrate`}
        className="lime-underline"
      >
        Label the candidate&apos;s outputs
      </Link>
    </span>
  );
}

/**
 * How far the judge behind a swap can be trusted: its agreement with a human
 * on the swap's own outputs, and each side's pass rate corrected for the
 * judge's errors.
 */
export function JudgeTrustCard({
  swap,
  trust,
  error,
}: {
  swap: Swap;
  trust: SwapJudgeTrust | undefined;
  error: Error | null;
}) {
  const t = trust;
  return (
    <section
      id="judge-trust"
      className="rounded-lg border border-border bg-card p-6 space-y-5 fade-up break-inside-avoid"
      aria-labelledby="judge-trust-title"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="judge-trust-title" className="eyebrow">
          Judge trust
        </h2>
        {t && (
          <Badge variant={t.gate === "open" ? "pass" : "outline"}>
            {t.gate === "open" ? "Verdict shown" : "Verdict withheld"}
          </Badge>
        )}
      </div>

      {error ? (
        <p className="text-sm text-destructive">{error.message}</p>
      ) : !t ? (
        <p className="text-sm text-muted-foreground">Measuring the judge…</p>
      ) : t.labelled === 0 ? (
        <div className="space-y-3 text-sm">
          <p className="max-w-2xl">
            No human has scored this swap&apos;s outputs, so nothing says the
            judge&apos;s pass and fail match yours. Score at least{" "}
            {t.thresholds.min_labels} of them, with at least{" "}
            {t.thresholds.min_per_class} you pass and{" "}
            {t.thresholds.min_per_class} you fail, and the judge is measured
            against you here.
          </p>
          <p className="print:hidden">
            <CalibrateLinks swap={swap} />
          </p>
        </div>
      ) : (
        <TrustBody swap={swap} t={t} />
      )}
    </section>
  );
}

function TrustBody({ swap, t }: { swap: Swap; t: SwapJudgeTrust }) {
  const level = Math.round(t.level * 100);
  return (
    <>
      <div className="space-y-1 text-sm">
        <p>
          <span className="font-mono tabular-nums">{t.labelled}</span> of{" "}
          <span className="font-mono tabular-nums">{t.paired_cases * 2}</span>{" "}
          outputs labelled by a human ({t.human_pass} passed, {t.human_fail}{" "}
          failed; {t.labelled_baseline} baseline, {t.labelled_candidate}{" "}
          candidate).
        </p>
        <p className="print:hidden">
          <CalibrateLinks swap={swap} />
        </p>
      </div>

      {(t.gate_reasons.length > 0 || t.caution) && (
        <ul className="space-y-2">
          {[...t.gate_reasons, ...(t.caution ? [t.caution] : [])].map((r) => (
            <li key={r} className="flex gap-2 text-sm text-muted-foreground">
              <TriangleAlert aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{r}</span>
            </li>
          ))}
        </ul>
      )}

      <dl className="grid grid-cols-1 sm:grid-cols-3 print:grid-cols-3 gap-px overflow-hidden rounded-lg border border-border bg-border">
        <Figure label="Agreement (weighted κ)" i={t.kappa} show={kappa} />
        <Figure label="Passes what you pass (TPR)" i={t.tpr} show={rate} />
        <Figure label="Fails what you fail (TNR)" i={t.tnr} show={rate} />
      </dl>

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>
              <span className="sr-only">Side</span>
            </TableHead>
            <TableHead className="text-right">Judge&apos;s pass rate</TableHead>
            <TableHead className="text-right">
              Corrected{" "}
              <span className="font-normal text-muted-foreground">
                [{level}% interval]
              </span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow>
            <TableCell>Baseline</TableCell>
            <Cell>{rate(t.baseline_judge_pass_rate)}</Cell>
            <Cell>
              {rate(t.baseline_corrected.value)}
              <Bounds i={t.baseline_corrected} show={rate} />
            </Cell>
          </TableRow>
          <TableRow>
            <TableCell>Candidate</TableCell>
            <Cell>{rate(t.candidate_judge_pass_rate)}</Cell>
            <Cell>
              {rate(t.candidate_corrected.value)}
              <Bounds i={t.candidate_corrected} show={rate} />
            </Cell>
          </TableRow>
          <TableRow>
            <TableCell>Difference</TableCell>
            <Cell>{points(swap.result.difference_pp)}</Cell>
            <Cell>
              {points(t.corrected_difference_pp.value)}
              <Bounds i={t.corrected_difference_pp} show={bound} />
            </Cell>
          </TableRow>
        </TableBody>
      </Table>

      <div className="max-w-3xl space-y-1.5 text-xs text-muted-foreground">
        <p>
          Corrected with the Rogan–Gladen formula, (judge&apos;s rate + TNR − 1)
          / (TPR + TNR − 1), using one TPR and TNR for both sides. It is shown
          beside the verdict, not used by it: the verdict still reads the
          judge&apos;s own pass rates.
        </p>
        <p>
          The verdict is shown once {t.thresholds.min_labels} outputs are
          labelled, at least {t.thresholds.min_per_class} passed and{" "}
          {t.thresholds.min_per_class} failed by the human, the judge beats
          chance (TPR + TNR above 1) and the lower end of κ is at least{" "}
          {t.thresholds.kappa_floor.toFixed(2)}.
        </p>
        <p>
          Intervals come from one bootstrap over the paired cases (
          {t.resamples.toLocaleString()} resamples, seed {t.seed})
          {t.undefined_share !== null && t.undefined_share > 0
            ? `; ${formatPct(t.undefined_share)} of resamples had no corrected estimate`
            : ""}
          . Labels are read now, so these numbers move as you label; they are
          not part of the report hash.
        </p>
      </div>
    </>
  );
}

/** A headline number, with its interval on a line of its own. */
function Figure({
  label,
  i,
  show,
}: {
  label: string;
  i: TrustInterval;
  show: (v: number | null) => string;
}) {
  return (
    <div className="bg-card p-4 space-y-1">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="space-y-0.5 font-mono tabular-nums">
        <span className="block text-lg">{show(i.value)}</span>
        {i.low !== null && i.high !== null && (
          <span className="block text-xs text-muted-foreground">
            [{show(i.low)}, {show(i.high)}]
          </span>
        )}
      </dd>
    </div>
  );
}

function Cell({ children }: { children: React.ReactNode }) {
  return (
    <TableCell className="text-right font-mono tabular-nums whitespace-nowrap">
      {children}
    </TableCell>
  );
}

"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import { formatPct } from "@/lib/format";
import type { RunListItem, SwapPlan } from "@/lib/types";
import { useDebounced } from "@/lib/use-debounced";

const DEFAULT_AGREEMENT_PCT = 85;

const points = (pp: number) => pp.toFixed(1);
const count = (n: number) => n.toLocaleString();
const level = (alpha: number) => `${Math.round((1 - alpha) * 100)}%`;

/** What every planner number assumes, and how far to trust it. */
function Reliably({ plan }: { plan: SwapPlan }) {
  return (
    <p className="text-xs text-muted-foreground">
      These numbers are for a candidate that is really as good as the baseline:
      it should come out “safe” {Math.round(plan.power * 10)} times in 10. They
      use a normal approximation, so read them as a guide.
    </p>
  );
}

/**
 * Before a swap: how many paired cases the tolerance needs. The agreement is
 * a guess until both runs are picked, then it is measured from their paired
 * results by the server, which uses the same code as the stored swap.
 */
export function PlannerBox({
  tolerancePp,
  baseline,
  candidate,
}: {
  /** null while the tolerance field is invalid. */
  tolerancePp: number | null;
  baseline: RunListItem | undefined;
  candidate: RunListItem | undefined;
}) {
  const [agreement, setAgreement] = useState(String(DEFAULT_AGREEMENT_PCT));
  const agreementPct = Number(agreement);
  const agreementError =
    agreement.trim() === "" || !Number.isFinite(agreementPct)
      ? "Enter a percentage"
      : agreementPct < 0 || agreementPct > 100
        ? "Between 0 and 100"
        : null;

  const measuring = Boolean(baseline && candidate);
  const tolerance = useDebounced(tolerancePp);
  const expected = useDebounced(agreementError ? null : agreementPct / 100);

  const params = new URLSearchParams();
  if (tolerance !== null) params.set("tolerance_pp", String(tolerance));
  if (expected !== null) params.set("agreement", String(expected));
  if (baseline && candidate) {
    params.set("baseline_run_id", baseline.id);
    params.set("candidate_run_id", candidate.id);
  } else if (baseline) {
    params.set("cases", String(baseline.total_cases));
  }
  const query = params.toString();

  const plan = useQuery({
    queryKey: ["swap-plan", query],
    queryFn: () => api<SwapPlan>(`/api/v1/swaps/plan?${query}`),
    enabled: tolerance !== null && (measuring || expected !== null),
    placeholderData: keepPreviousData,
  });
  const data = plan.data;
  const measured = data?.agreement_source === "measured";

  return (
    <div className="rounded-md border border-border p-4 space-y-3">
      <p className="eyebrow">How many cases you need</p>

      {measuring && measured && data ? (
        <p className="text-sm">
          Agreement{" "}
          <span className="font-mono tabular-nums">
            {formatPct(data.agreement)}
          </span>{" "}
          <Badge variant="outline" className="px-1.5 py-0 text-[10px]">
            measured
          </Badge>{" "}
          <span className="text-muted-foreground">
            on {count(data.cases ?? 0)} paired cases
            {data.agreement_low !== null && data.agreement_high !== null && (
              <>
                , {level(data.alpha)} range {formatPct(data.agreement_low)} to{" "}
                {formatPct(data.agreement_high)}
              </>
            )}
            .
          </span>
        </p>
      ) : (
        <div className="space-y-2">
          <Label htmlFor="agreement">Expected agreement (%)</Label>
          <Input
            id="agreement"
            inputMode="decimal"
            className="max-w-32"
            value={agreement}
            onChange={(e) => setAgreement(e.target.value)}
            aria-invalid={agreementError ? true : undefined}
            aria-describedby="agreement-help"
          />
          {agreementError ? (
            <p className="text-sm text-destructive">{agreementError}</p>
          ) : (
            <p id="agreement-help" className="text-xs text-muted-foreground">
              The share of cases where both models pass or both fail. A guess
              until both runs are picked; then it is measured.
              {measuring &&
                data &&
                !plan.isPlaceholderData &&
                " These two runs share no scored case, so the guess is used."}
            </p>
          )}
        </div>
      )}

      {plan.error ? (
        <p className="text-sm text-destructive">{plan.error.message}</p>
      ) : tolerancePp === null ? (
        <p className="text-sm text-muted-foreground">
          Enter a tolerance to see how many cases it needs.
        </p>
      ) : data ? (
        <div className="space-y-2" aria-live="polite">
          <p className="text-base">
            You need about{" "}
            <span className="font-mono tabular-nums font-medium">
              {count(data.cases_needed)}
            </span>{" "}
            paired cases
            {data.cases !== null ? (
              <>
                . You have{" "}
                <span className="font-mono tabular-nums font-medium">
                  {count(data.cases)}
                </span>
                {data.enough ? ", which is enough." : "."}
              </>
            ) : (
              "."
            )}
          </p>
          {data.enough === false && data.smallest_tolerance_pp !== null && (
            <p className="text-sm text-muted-foreground">
              With {count(data.cases ?? 0)}, the smallest tolerance that could
              reliably come out safe is about{" "}
              {points(data.smallest_tolerance_pp)} points.
            </p>
          )}
          {data.cases_needed_low !== null &&
            data.cases_needed_high !== null && (
              <p className="text-sm text-muted-foreground">
                Across the agreement range: {count(data.cases_needed_low)} to{" "}
                {count(data.cases_needed_high)} cases.
              </p>
            )}
          <Reliably plan={data} />
        </div>
      ) : null}
    </div>
  );
}

/**
 * After a swap: how small a tolerance its cases could have confirmed, with the
 * range that comes from measuring agreement on those same cases.
 */
export function PlannerNote({ plan }: { plan: SwapPlan }) {
  const n = plan.cases ?? 0;
  const agreement = formatPct(plan.agreement);
  const tolerance = `${plan.tolerance_pp} points`;

  let sentence: string;
  if (plan.smallest_tolerance_pp === null) {
    sentence = `With only ${count(n)} paired cases no verdict was possible: at least 10 are needed. At ${agreement} agreement, a tolerance of ${tolerance} needs about ${count(plan.cases_needed)} paired cases.`;
  } else if (plan.enough) {
    sentence = `With ${count(n)} paired cases at ${agreement} agreement, this swap could reliably show “safe” for a tolerance of about ${points(plan.smallest_tolerance_pp)} points or more. Yours, ${tolerance}, was within reach.`;
  } else {
    sentence = `With ${count(n)} paired cases at ${agreement} agreement, the smallest tolerance this swap could reliably show as “safe” was about ${points(plan.smallest_tolerance_pp)} points. Yours was ${tolerance}, which needs about ${count(plan.cases_needed)} paired cases.`;
  }

  const { agreement_low: aLow, agreement_high: aHigh } = plan;
  const { cases_needed_low: nLow, cases_needed_high: nHigh } = plan;
  const { smallest_tolerance_low_pp: tLow, smallest_tolerance_high_pp: tHigh } =
    plan;

  return (
    <section className="rounded-lg border border-border bg-card p-6 space-y-3 fade-up break-inside-avoid">
      <p className="eyebrow">Were there enough cases?</p>
      <p className="max-w-2xl leading-relaxed">{sentence}</p>
      {aLow !== null && aHigh !== null && nLow !== null && nHigh !== null && (
        <p className="max-w-2xl text-sm text-muted-foreground">
          The agreement was measured on these same cases, so it is uncertain:{" "}
          {level(plan.alpha)} range {formatPct(aLow)} to {formatPct(aHigh)}.
          Across that range,{" "}
          {tLow !== null &&
            tHigh !== null &&
            `the smallest tolerance is about ${points(tLow)} to ${points(tHigh)} points, and `}
          {tolerance} needs {count(nLow)} to {count(nHigh)} cases.
        </p>
      )}
      <Reliably plan={plan} />
    </section>
  );
}

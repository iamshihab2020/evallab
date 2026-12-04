"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Printer, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { QueryError } from "@/components/query-error";
import {
  JudgeTrustCard,
  useJudgeTrust,
  VerdictState,
} from "@/components/judge-trust";
import { DetailSkeleton } from "@/components/skeleton";
import { PlannerNote } from "@/components/swap-planner";
import { ReportProof } from "@/components/swap-report";
import { WhereItChanged } from "@/components/swap-slices";
import { IntervalBar, verdictSentence } from "@/components/swap-verdict";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Verdict } from "@/components/verdict";
import { api } from "@/lib/api";
import { formatDateTime, formatP, formatPct, formatSigned } from "@/lib/format";
import { modelName } from "@/lib/models";
import type {
  Swap,
  SwapPinnedRun,
  SwapResult,
  SwapRunSummary,
} from "@/lib/types";
import { useAccess } from "@/lib/use-access";

const SETTING_LABEL = {
  system_prompt: "system prompt",
  temperature: "temperature",
  max_tokens: "max tokens",
} as const;

function alsoChanged(changed: SwapResult["settings_changed"]): string {
  if (changed === null) return "Unknown: one run's settings are gone";
  if (changed.length === 0) return "Nothing besides the model";
  return changed.map((c) => SETTING_LABEL[c]).join(", ");
}

export default function SwapPage() {
  const { id } = useParams<{ id: string }>();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["swaps", id],
    queryFn: () => api<Swap>(`/api/v1/swaps/${id}`),
  });
  const trust = useJudgeTrust(id);

  if (isLoading) return <DetailSkeleton />;
  if (error)
    return <QueryError error={error} what="swap" onRetry={() => refetch()} />;
  if (!data) return null;

  const r = data.result;
  const withheld = trust.data?.gate === "withheld";
  return (
    <div className="space-y-6">
      <PageHeader
        back={{ href: "/swaps", label: "Swaps" }}
        eyebrow={
          <>
            <Link
              href="/swaps"
              className="hover:text-foreground transition-colors"
            >
              Swaps
            </Link>
            <span className="mx-1.5 opacity-40">/</span>
            <span>{formatDateTime(data.created_at)}</span>
          </>
        }
        title={data.name}
        action={
          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" onClick={() => window.print()}>
              <Printer aria-hidden className="h-4 w-4" />
              Print
            </Button>
            <DeleteSwap id={data.id} />
          </div>
        }
      />

      <section className="rounded-lg border border-border bg-card p-6 space-y-5 fade-up break-inside-avoid">
        <div className="flex flex-wrap items-center gap-3">
          <VerdictState
            verdict={r.verdict}
            trust={trust.data}
            failed={!!trust.error}
          />
          <span className="text-sm text-muted-foreground">
            tolerance: a drop of {data.tolerance_pp} points
          </span>
        </div>
        {withheld && (
          <p className="max-w-2xl text-sm">
            {trust.data?.gate_reasons[0]}{" "}
            <a href="#judge-trust" className="lime-underline print:hidden">
              What the judge needs
            </a>
          </p>
        )}
        <p
          className={
            withheld
              ? "max-w-2xl text-base leading-relaxed text-muted-foreground"
              : "max-w-2xl text-base leading-relaxed"
          }
        >
          {withheld && "On the judge's scores alone: "}
          {verdictSentence(r, data.tolerance_pp)}
        </p>
        <IntervalBar result={r} tolerancePp={data.tolerance_pp} />
      </section>

      <JudgeTrustCard swap={data} trust={trust.data} error={trust.error} />

      <section
        className="grid grid-cols-2 md:grid-cols-4 print:grid-cols-4 gap-px overflow-hidden rounded-lg border border-border bg-border fade-up break-inside-avoid"
        aria-label="Numbers behind the verdict"
      >
        <Figure
          label="Baseline pass rate"
          value={formatPct(r.baseline_pass_rate)}
        />
        <Figure
          label="Candidate pass rate"
          value={formatPct(r.candidate_pass_rate)}
        />
        <Figure
          label="Difference"
          value={`${formatSigned(r.difference_pp)} pts`}
        />
        <Figure label="Cases compared" value={String(r.paired_cases)} />
        <Figure
          label="Passed before, failed now"
          value={String(r.flips.to_fail)}
        />
        <Figure
          label="Failed before, passed now"
          value={String(r.flips.to_pass)}
        />
        <Figure label="Left out (errors)" value={String(r.excluded_errored)} />
        <Figure label="In one run only" value={String(r.unpaired)} />
      </section>

      {r.warnings.length > 0 && (
        <section className="rounded-lg border border-border bg-card p-5 space-y-2 fade-up break-inside-avoid">
          <p className="eyebrow">Read with care</p>
          <ul className="space-y-2">
            {r.warnings.map((w) => (
              <li key={w} className="flex gap-2 text-sm text-muted-foreground">
                <TriangleAlert
                  aria-hidden
                  className="mt-0.5 h-4 w-4 shrink-0"
                />
                <span>{w}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {r.planner && <PlannerNote plan={r.planner} />}

      <WhereItChanged swap={data} />

      <section className="rounded-lg border border-border bg-card p-6 space-y-4 fade-up break-inside-avoid">
        <p className="eyebrow">What was compared</p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Side
            label="Baseline"
            run={data.baseline}
            pinned={r.pinned.baseline}
          />
          <Side
            label="Candidate"
            run={data.candidate}
            pinned={r.pinned.candidate}
          />
        </div>
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-2 text-sm">
          <Meta label="Cases">
            <span className="inline-flex flex-wrap items-baseline justify-end gap-x-2">
              <span>{data.baseline?.test_set_name ?? "—"}</span>
              <span
                className="font-mono text-xs text-muted-foreground"
                title="Content hash of the frozen cases"
              >
                {r.pinned.snapshot_content_hash.slice(0, 12)}
                {r.pinned.snapshot_backfilled ? ", copied later" : ""}
              </span>
            </span>
          </Meta>
          <Meta label="Judge">
            {modelName(r.pinned.judge_model)}
            {r.pinned.judge_rubric_version !== null &&
              `, rubric v${r.pinned.judge_rubric_version}`}
          </Meta>
          <Meta label="Also changed">{alsoChanged(r.settings_changed)}</Meta>
          <Meta label="Sign test on flips">
            <span className="inline-flex items-center gap-2">
              <Verdict verdict={r.sign_test.reading} />
              <span className="font-mono text-xs">
                {formatP(r.sign_test.p_value)}
              </span>
            </span>
          </Meta>
          <Meta label="Method">
            <span className="font-mono text-xs">
              bootstrap over cases, {r.method.resamples.toLocaleString()}{" "}
              resamples, seed {r.method.seed}, α {data.alpha}
              {r.method.zero_count_guard ? ", zero-failure bound" : ""}, v
              {r.method.version}
            </span>
          </Meta>
        </dl>
      </section>

      <ReportProof swap={data} />
    </div>
  );
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-card p-4 space-y-1">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="font-mono text-xl tabular-nums">{value}</p>
    </div>
  );
}

function Meta({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-border/60 py-1.5">
      <dt className="text-muted-foreground shrink-0">{label}</dt>
      <dd className="text-right min-w-0">{children}</dd>
    </div>
  );
}

/**
 * One side of the swap. The agent name is read live and can be renamed; the
 * model, provider, origin and config hash are the pinned values the report
 * was computed from.
 */
function Side({
  label,
  run,
  pinned,
}: {
  label: string;
  run: SwapRunSummary | null;
  pinned: SwapPinnedRun;
}) {
  return (
    <div className="rounded-md border border-border p-4 space-y-1.5">
      <p className="eyebrow">{label}</p>
      <Link
        href={`/runs/${pinned.run_id}`}
        className="lime-underline font-medium"
      >
        {run?.agent_name ?? "Run"}
      </Link>
      <p className="text-sm">
        {pinned.model ?? "model unknown"}
        <span className="text-muted-foreground"> on {pinned.provider}</span>
      </p>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        {pinned.origin === "imported" ? (
          <Badge variant="outline" className="px-1.5 py-0 text-[10px]">
            imported
          </Badge>
        ) : (
          run &&
          run.agent_version !== null && (
            <span className="font-mono">v{run.agent_version}</span>
          )
        )}
        <span className="font-mono" title="Config hash">
          {pinned.config_hash.slice(0, 12)}
        </span>
      </div>
    </div>
  );
}

function DeleteSwap({ id }: { id: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { readOnly } = useAccess();
  const [open, setOpen] = useState(false);
  const remove = useMutation({
    mutationFn: () => api(`/api/v1/swaps/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["swaps"] });
      toast.success("Swap deleted. Its runs can be retried or deleted again.");
      router.push("/swaps");
    },
    onError: (e) => toast.error(e.message),
  });

  if (readOnly) return null;
  return (
    <>
      <Button variant="ghost" onClick={() => setOpen(true)}>
        Delete
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this swap?</DialogTitle>
            <DialogDescription>
              The decision and its numbers are removed. The two runs stay, and
              can be retried or deleted again.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              loading={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Delete swap
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

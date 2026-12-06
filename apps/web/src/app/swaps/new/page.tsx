"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { QueryError } from "@/components/query-error";
import { groupByTestSet, isPickable, RunPicker } from "@/components/run-picker";
import { PlannerBox } from "@/components/swap-planner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import { modelName } from "@/lib/models";
import type { RunListItem, Swap } from "@/lib/types";

const DEFAULT_TOLERANCE = 5;

export default function NewSwapPage() {
  return (
    <div>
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
            <span>New</span>
          </>
        }
        title="New swap"
        blurb="Pick the run of the model you use today and the run of the one you are considering. Both must have scored the same cases with the same judge."
      />
      {/* useSearchParams needs a Suspense boundary on a prerendered route. */}
      <Suspense fallback={null}>
        <NewSwapForm />
      </Suspense>
    </div>
  );
}

function NewSwapForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();

  const runs = useQuery({
    queryKey: ["runs"],
    queryFn: () => api<RunListItem[]>("/api/v1/runs"),
  });

  // Seeded from ?baseline=&candidate=, as the import page links here.
  const [baselineId, setBaselineId] = useState(
    () => searchParams.get("baseline") ?? undefined,
  );
  const [candidateId, setCandidateId] = useState(
    () => searchParams.get("candidate") ?? undefined,
  );
  const [name, setName] = useState("");
  const [tolerance, setTolerance] = useState(String(DEFAULT_TOLERANCE));

  const completed = (runs.data ?? []).filter(
    (r) => r.status === "completed" && isPickable(r),
  );
  const baseline = completed.find((r) => r.id === baselineId);
  const candidate = completed.find((r) => r.id === candidateId);
  // Only runs that can be paired with the baseline: same test set, same judge.
  const candidates = baseline
    ? completed.filter(
        (r) =>
          r.id !== baseline.id &&
          r.test_set_id === baseline.test_set_id &&
          r.judge_model === baseline.judge_model,
      )
    : [];

  const tolerancePp = Number(tolerance);
  const toleranceError =
    tolerance.trim() === "" || !Number.isFinite(tolerancePp)
      ? "Enter a number of points"
      : tolerancePp <= 0 || tolerancePp > 100
        ? "Between 0 and 100 points"
        : null;

  const defaultName =
    baseline && candidate
      ? `${baseline.agent_name} → ${candidate.agent_name}`
      : "";

  const create = useMutation({
    mutationFn: () =>
      api<Swap>("/api/v1/swaps", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim() || defaultName,
          baseline_run_id: baselineId,
          candidate_run_id: candidateId,
          tolerance_pp: tolerancePp,
        }),
      }),
    onSuccess: (swap) => {
      queryClient.invalidateQueries({ queryKey: ["swaps"] });
      router.push(`/swaps/${swap.id}`);
    },
    onError: (e) => toast.error(e.message),
  });

  if (runs.error) {
    return (
      <QueryError
        error={runs.error}
        what="runs"
        onRetry={() => runs.refetch()}
      />
    );
  }

  const ready = Boolean(baseline && candidate && !toleranceError);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (ready) create.mutate();
        }}
        className="lg:col-span-2 space-y-6 rounded-lg border border-border bg-card p-6 fade-up"
      >
        <div className="space-y-2">
          <Label htmlFor="baseline">Baseline: the model in use today</Label>
          <RunPicker
            id="baseline"
            groups={groupByTestSet(completed)}
            runs={completed}
            value={baseline}
            onValueChange={(id) => {
              setBaselineId(id);
              const next = completed.find((r) => r.id === id);
              if (
                candidate &&
                next &&
                (candidate.test_set_id !== next.test_set_id ||
                  candidate.judge_model !== next.judge_model ||
                  candidate.id === next.id)
              ) {
                setCandidateId(undefined);
              }
            }}
            placeholder={
              runs.isLoading ? "Loading runs…" : "Pick a completed run"
            }
            disabled={runs.isLoading}
          />
        </div>

        <div className="space-y-2">
          <Label htmlFor="candidate">
            Candidate: the model you are considering
          </Label>
          <RunPicker
            id="candidate"
            groups={groupByTestSet(candidates)}
            runs={completed}
            value={candidate}
            onValueChange={setCandidateId}
            placeholder={
              !baseline
                ? "Pick the baseline first"
                : candidates.length === 0
                  ? "No other run on these cases with this judge"
                  : "Pick a completed run"
            }
            disabled={!baseline || candidates.length === 0}
          />
          {baseline && (
            <p className="text-xs text-muted-foreground">
              Listed: completed runs on {baseline.test_set_name} judged by{" "}
              {modelName(baseline.judge_model)}.
            </p>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
          <div className="space-y-2">
            <Label htmlFor="tolerance">Tolerance (points)</Label>
            <Input
              id="tolerance"
              inputMode="decimal"
              value={tolerance}
              onChange={(e) => setTolerance(e.target.value)}
              aria-invalid={toleranceError ? true : undefined}
              aria-describedby="tolerance-help"
            />
            {toleranceError ? (
              <p className="text-sm text-destructive">{toleranceError}</p>
            ) : (
              <p id="tolerance-help" className="text-xs text-muted-foreground">
                The largest drop in pass rate you would accept. With 5, a
                candidate that passes 80% where the baseline passed 85% is still
                acceptable.
              </p>
            )}
          </div>
          <div className="space-y-2">
            <Label htmlFor="name">Name (optional)</Label>
            <Input
              id="name"
              placeholder={defaultName || "e.g. gpt-4o to gpt-5.1"}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
        </div>

        <PlannerBox
          tolerancePp={toleranceError ? null : tolerancePp}
          baseline={baseline}
          candidate={candidate}
        />

        <div className="flex items-center gap-2 pt-2">
          <Button
            type="submit"
            variant="primary"
            size="lg"
            disabled={!ready}
            loading={create.isPending}
          >
            Decide
          </Button>
          <Button type="button" variant="ghost" size="lg" asChild>
            <Link href="/swaps">Cancel</Link>
          </Button>
        </div>
      </form>

      <aside
        className="space-y-4 fade-up self-start lg:sticky lg:top-20"
        style={{ animationDelay: "120ms" }}
      >
        <div className="rounded-lg border border-border bg-card p-5 space-y-3 text-sm text-muted-foreground">
          <p className="eyebrow">How it decides</p>
          <p>
            It compares the two runs case by case and estimates how much the
            pass rate changed, with a range for the true change.
          </p>
          <ul className="space-y-1.5">
            <li>
              <span className="text-foreground">Safe</span>: even the worst end
              of the range is a smaller drop than your tolerance.
            </li>
            <li>
              <span className="text-foreground">Not safe</span>: even the best
              end is a bigger drop.
            </li>
            <li>
              <span className="text-foreground">Not enough data</span>: the
              range crosses your tolerance.
            </li>
          </ul>
          <p>The answer is stored, so it does not change later.</p>
        </div>
      </aside>
    </div>
  );
}

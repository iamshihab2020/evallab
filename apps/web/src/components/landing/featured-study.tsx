"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { Skeleton } from "@/components/skeleton";
import { StudyFinding } from "@/components/study/finding";
import { Button } from "@/components/ui/button";
import { Hypotheses } from "@/components/study/hypotheses";
import { api } from "@/lib/api";
import { labelProgress } from "@/lib/study";
import type { StudyDetail, StudyListItem } from "@/lib/types";

/** The study with the most runs; on a tie, the newest. */
function pickStudy(studies: StudyListItem[]): StudyListItem | null {
  return (
    [...studies].sort(
      (a, b) =>
        b.run_count - a.run_count || b.created_at.localeCompare(a.created_at),
    )[0] ?? null
  );
}

/**
 * The landing page's live study section. It reports the protocol's readings
 * as they stand and nothing more: until the human labels are in it says so,
 * and only then leads with a finding.
 */
export function FeaturedStudy() {
  const list = useQuery({
    queryKey: ["studies"],
    queryFn: () => api<StudyListItem[]>("/api/v1/studies"),
  });
  const picked = pickStudy(list.data ?? []);
  const detail = useQuery({
    queryKey: ["studies", picked?.id],
    queryFn: () => api<StudyDetail>(`/api/v1/studies/${picked!.id}`),
    enabled: !!picked,
  });

  if (list.isLoading || (picked && detail.isLoading))
    return (
      <div role="status" aria-label="Loading the study" className="space-y-6">
        <Skeleton className="h-9 w-4/5" />
        <Skeleton className="h-4 w-2/5" />
        <Skeleton className="h-40 rounded-lg" />
      </div>
    );
  if (list.error || detail.error)
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground">
          The study couldn’t be loaded right now. The API may still be waking
          up; try again in a minute.
        </p>
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => {
            list.refetch();
            if (picked) detail.refetch();
          }}
        >
          Try again
        </Button>
      </div>
    );
  if (!picked || !detail.data)
    return (
      <p className="text-sm text-muted-foreground">
        No study has been run on this instance yet. From{" "}
        <code className="font-mono text-xs">apps/api</code>, run{" "}
        <code className="font-mono text-xs">
          uv run python scripts/judge_study.py run
        </code>
        .
      </p>
    );

  const study = detail.data;
  const { results } = study;
  const { scored, outputs } = labelProgress(study);
  const testSets = new Set(study.runs.map((r) => r.test_set_id)).size;
  const judges = results.raters.filter(
    (r) => r.kind === "judge" && r.cost_per_100_usd !== null,
  );

  return (
    <div className="space-y-8">
      <div className="space-y-3">
        <h3 className="font-display max-w-3xl text-2xl leading-snug sm:text-3xl">
          {study.question ?? study.name}
        </h3>
        <p className="font-mono text-xs text-muted-foreground">
          {results.outputs} outputs from {testSets} test sets, scored by{" "}
          {results.raters.length} raters:{" "}
          {results.raters.map((r) => r.label).join(", ")}
        </p>
      </div>

      {scored < outputs ? (
        <p className="max-w-3xl rounded-md border border-border bg-card px-4 py-3 text-sm text-muted-foreground">
          <span className="font-medium text-foreground">
            Human labels: {scored} of {outputs}.
          </span>{" "}
          The judges have scored every output. The comparison with people (H1)
          waits for the human labels, so no headline finding is stated yet.
        </p>
      ) : (
        <StudyFinding study={study} />
      )}

      <Hypotheses study={study} />

      {judges.length > 0 && (
        <dl className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
          {judges.map((j) => (
            <div key={j.key} className="space-y-1 bg-card px-5 py-4">
              <dt className="text-xs text-muted-foreground">{j.label}</dt>
              <dd className="font-mono text-sm tabular-nums">
                ${j.cost_per_100_usd!.toFixed(4)}{" "}
                <span className="text-muted-foreground">per 100 calls</span>
              </dd>
              {j.median_latency_ms !== null && (
                <dd className="font-mono text-xs tabular-nums text-muted-foreground">
                  median {Math.round(j.median_latency_ms)} ms
                </dd>
              )}
            </div>
          ))}
        </dl>
      )}

      <Link
        href={`/studies/${study.id}`}
        className="group inline-flex items-center gap-1.5 text-sm font-medium underline-offset-4 hover:underline"
      >
        Open the full study: agreement matrix, intervals, every run
        <ArrowRight
          aria-hidden
          className="h-4 w-4 transition-transform motion-safe:group-hover:translate-x-0.5"
        />
      </Link>
    </div>
  );
}

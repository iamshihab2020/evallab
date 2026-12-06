"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { PassRate, PassRateBar } from "@/components/pass-rate";
import { QueryError } from "@/components/query-error";
import { RowLink, RowList } from "@/components/row-link";
import { RunLabel, RunStatusBadge } from "@/components/run-label";
import { ListSkeleton } from "@/components/skeleton";
import { StatStrip } from "@/components/stat-strip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { formatDateTime, formatPct } from "@/lib/format";
import type { RunListItem } from "@/lib/types";

export default function RunsPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["runs"],
    queryFn: () => api<RunListItem[]>("/api/v1/runs"),
  });

  const total = data?.length ?? 0;
  const completed = (data ?? []).filter((r) => r.status === "completed");
  // Baselines only: a re-judge re-scores another run's outputs, so counting it
  // would weigh those outputs twice. Runs with no pass rate (nothing scored)
  // are left out rather than counted as 0%.
  const baselineRates = completed
    .filter((r) => r.source_run_id === null)
    .map((r) => r.pass_rate)
    .filter((rate) => rate !== null);
  const avgPass =
    baselineRates.length > 0
      ? baselineRates.reduce((s, rate) => s + rate, 0) / baselineRates.length
      : null;

  return (
    <div>
      <PageHeader
        title="Runs"
        blurb="One agent scored against one test set. Open a run for its full stats."
        action={
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="secondary">
              <Link href="/swaps/import">Import outputs</Link>
            </Button>
            <Button asChild variant="primary">
              <Link href="/runs/new">New run</Link>
            </Button>
          </div>
        }
      />

      {isLoading ? (
        <ListSkeleton />
      ) : error ? (
        <QueryError error={error} what="runs" onRetry={() => refetch()} />
      ) : data && data.length === 0 ? (
        <EmptyState
          title="No runs yet"
          description="A run scores one agent on one test set. 30 cases take about two minutes on the free tier."
          action={
            <Button asChild variant="primary">
              <Link href="/runs/new">Start a run</Link>
            </Button>
          }
        />
      ) : (
        <>
          <StatStrip
            items={[
              { label: total === 1 ? "run" : "runs", value: total },
              { label: "completed", value: completed.length },
              {
                label: "avg pass, baseline runs",
                value: avgPass !== null ? formatPct(avgPass) : "—",
              },
            ]}
          />
          <RowList>
            {data?.map((r) => (
              <RowLink key={r.id} href={`/runs/${r.id}`}>
                <div className="flex-1 min-w-0">
                  <RunLabel run={r} className="text-sm sm:text-base" />
                  <div className="mt-1.5 flex flex-wrap items-center gap-3">
                    <RunStatusBadge status={r.status} />
                    {r.pass_rate !== null && (
                      <PassRate
                        rate={r.pass_rate}
                        className="text-xs md:hidden"
                      />
                    )}
                    {r.errored_cases > 0 && (
                      <Badge variant="destructive">
                        {r.errored_cases} errored
                      </Badge>
                    )}
                    <span className="text-xs text-muted-foreground font-mono">
                      {formatDateTime(r.started_at)}
                    </span>
                  </div>
                </div>

                <div className="hidden md:flex items-center gap-3 w-48">
                  {r.pass_rate !== null ? (
                    <>
                      <PassRateBar rate={r.pass_rate} />
                      <PassRate
                        rate={r.pass_rate}
                        className="text-sm w-14 text-right"
                      />
                    </>
                  ) : (
                    <span className="text-xs text-muted-foreground font-mono w-full text-right">
                      {r.completed_cases}/{r.total_cases}
                    </span>
                  )}
                </div>
              </RowLink>
            ))}
          </RowList>
        </>
      )}
    </div>
  );
}

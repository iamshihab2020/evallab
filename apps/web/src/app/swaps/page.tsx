"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { QueryError } from "@/components/query-error";
import { RowLink, RowList } from "@/components/row-link";
import { ListSkeleton } from "@/components/skeleton";
import { StatStrip } from "@/components/stat-strip";
import { SwapVerdictBadge } from "@/components/swap-verdict";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { formatDateTime, formatSigned } from "@/lib/format";
import type { Swap } from "@/lib/types";

export default function SwapsPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["swaps"],
    queryFn: () => api<Swap[]>("/api/v1/swaps"),
  });

  const safe = (data ?? []).filter((s) => s.result.verdict === "safe").length;

  return (
    <div>
      <PageHeader
        title="Swaps"
        blurb="Can the candidate model replace the one you use today? Each swap tests that against a drop you are willing to accept, and keeps the answer."
        action={
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="secondary">
              <Link href="/swaps/import">Import outputs</Link>
            </Button>
            <Button asChild variant="primary">
              <Link href="/swaps/new">New swap</Link>
            </Button>
          </div>
        }
      />

      {isLoading ? (
        <ListSkeleton />
      ) : error ? (
        <QueryError error={error} what="swaps" onRetry={() => refetch()} />
      ) : data && data.length === 0 ? (
        <EmptyState
          title="No swaps yet"
          description="A swap needs two completed runs on the same cases: the model you use today and the one you are considering. Import both models' outputs, or run two agents on one test set."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Button asChild variant="secondary">
                <Link href="/swaps/import">Import outputs</Link>
              </Button>
              <Button asChild variant="primary">
                <Link href="/swaps/new">New swap</Link>
              </Button>
            </div>
          }
        />
      ) : (
        <>
          <StatStrip
            items={[
              {
                label: data?.length === 1 ? "swap" : "swaps",
                value: data?.length ?? 0,
              },
              { label: "safe", value: safe },
            ]}
          />
          <RowList>
            {data?.map((s) => (
              <RowLink key={s.id} href={`/swaps/${s.id}`}>
                <div className="flex-1 min-w-0 space-y-1">
                  <div className="flex items-baseline gap-3 flex-wrap">
                    <span className="font-medium text-base">{s.name}</span>
                    <SwapVerdictBadge verdict={s.result.verdict} />
                  </div>
                  <p className="text-sm text-muted-foreground truncate">
                    {s.baseline?.agent_name ?? "baseline"}
                    <span className="mx-1.5" aria-hidden>
                      →
                    </span>
                    <span className="sr-only"> to </span>
                    {s.candidate?.agent_name ?? "candidate"}
                    {s.baseline && (
                      <span className="ml-2 text-xs">
                        on {s.baseline.test_set_name}
                      </span>
                    )}
                  </p>
                </div>
                <div className="hidden md:flex items-center gap-5 text-xs text-muted-foreground whitespace-nowrap">
                  <span>
                    <span className="font-mono tabular-nums text-foreground">
                      {formatSigned(s.result.difference_pp)}
                    </span>{" "}
                    points
                  </span>
                  <span>
                    tolerance{" "}
                    <span className="font-mono tabular-nums text-foreground">
                      {s.tolerance_pp}
                    </span>
                  </span>
                  <span>
                    <span className="font-mono tabular-nums text-foreground">
                      {s.result.paired_cases}
                    </span>{" "}
                    cases
                  </span>
                  <span className="font-mono">
                    {formatDateTime(s.created_at)}
                  </span>
                </div>
              </RowLink>
            ))}
          </RowList>
        </>
      )}
    </div>
  );
}

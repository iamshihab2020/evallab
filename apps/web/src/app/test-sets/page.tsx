"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { QueryError } from "@/components/query-error";
import { RowLink, RowList } from "@/components/row-link";
import { ListSkeleton } from "@/components/skeleton";
import { StatStrip } from "@/components/stat-strip";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { SeedLoadResult, TestSet } from "@/lib/types";

export default function TestSetsPage() {
  const queryClient = useQueryClient();

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["test-sets"],
    queryFn: () => api<TestSet[]>("/api/v1/test-sets"),
  });

  const seedMutation = useMutation({
    mutationFn: () =>
      api<SeedLoadResult>("/api/v1/seeds/sms-support-v1", { method: "POST" }),
    onSuccess: (r) => {
      toast.success(
        r.already_loaded ? "Seed data already loaded" : "Seed data loaded",
      );
      queryClient.invalidateQueries({ queryKey: ["test-sets"] });
      queryClient.invalidateQueries({ queryKey: ["agents"] });
    },
    onError: (e) => toast.error(e.message),
  });

  const totalCases = (data ?? []).reduce((sum, t) => sum + t.case_count, 0);

  return (
    <div>
      <PageHeader
        title="Test sets"
        blurb="Lists of inputs, each with the behaviour it should get. Runs score agents against them."
        action={
          <Button asChild variant="primary">
            <Link href="/test-sets/new">New test set</Link>
          </Button>
        }
      />

      {isLoading ? (
        <ListSkeleton />
      ) : error ? (
        <QueryError error={error} what="test sets" onRetry={() => refetch()} />
      ) : data && data.length === 0 ? (
        <EmptyState
          title="No test sets yet"
          description="Load the SMS support demo (30 cases, 2 agents) or write your own."
          action={
            <div className="flex gap-2 justify-center">
              <Button
                variant="primary"
                loading={seedMutation.isPending}
                onClick={() => seedMutation.mutate()}
              >
                Load demo data
              </Button>
              <Button asChild variant="outline">
                <Link href="/test-sets/new">New test set</Link>
              </Button>
            </div>
          }
        />
      ) : (
        <>
          <StatStrip
            items={[
              {
                label: data && data.length === 1 ? "test set" : "test sets",
                value: data?.length ?? 0,
              },
              { label: "total cases", value: totalCases },
            ]}
          />
          <RowList>
            {data?.map((ts) => (
              <RowLink key={ts.id} href={`/test-sets/${ts.id}`}>
                <div className="flex-1 min-w-0">
                  <div className="flex items-baseline gap-3">
                    <span className="font-medium text-base truncate">
                      {ts.name}
                    </span>
                    <span className="text-xs font-mono text-muted-foreground tabular-nums shrink-0">
                      {ts.case_count} {ts.case_count === 1 ? "case" : "cases"}
                    </span>
                  </div>
                  {ts.description && (
                    <p className="mt-1 text-sm text-muted-foreground line-clamp-1">
                      {ts.description}
                    </p>
                  )}
                </div>
                <span className="hidden sm:block font-mono text-xs text-muted-foreground tabular-nums whitespace-nowrap">
                  {formatDateTime(ts.created_at)}
                </span>
              </RowLink>
            ))}
          </RowList>
        </>
      )}
    </div>
  );
}

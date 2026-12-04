"use client";

import { useQuery } from "@tanstack/react-query";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { QueryError } from "@/components/query-error";
import { RowLink, RowList } from "@/components/row-link";
import { ListSkeleton } from "@/components/skeleton";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { StudyListItem } from "@/lib/types";

export default function StudiesPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["studies"],
    queryFn: () => api<StudyListItem[]>("/api/v1/studies"),
  });

  return (
    <div>
      <PageHeader
        title="Studies"
        blurb="A study pins a set of runs and compares every rater that scored their outputs: the run's judge, other judges that re-scored the same outputs, and you."
      />
      {isLoading ? (
        <ListSkeleton rows={2} />
      ) : error ? (
        <QueryError error={error} what="studies" onRetry={() => refetch()} />
      ) : !data || data.length === 0 ? (
        <EmptyState
          title="No studies yet"
          description={
            <>
              A study is started from the command line. In{" "}
              <code className="font-mono text-xs">apps/api</code>, run{" "}
              <code className="font-mono text-xs">
                uv run python scripts/judge_study.py run
              </code>
            </>
          }
        />
      ) : (
        <RowList>
          {data.map((s) => (
            <RowLink key={s.id} href={`/studies/${s.id}`}>
              <div className="flex-1 min-w-0">
                <p className="font-medium truncate">{s.name}</p>
                {s.question && (
                  <p className="mt-1 text-sm text-muted-foreground">
                    {s.question}
                  </p>
                )}
                <p className="mt-1.5 text-xs text-muted-foreground font-mono">
                  {s.run_count} {s.run_count === 1 ? "run" : "runs"}, started{" "}
                  {formatDateTime(s.created_at)}
                </p>
              </div>
            </RowLink>
          ))}
        </RowList>
      )}
    </div>
  );
}

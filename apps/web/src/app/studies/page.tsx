"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { QueryError } from "@/components/query-error";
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
        <p className="text-sm text-muted-foreground font-mono">Loading…</p>
      ) : error ? (
        <QueryError error={error} what="studies" onRetry={() => refetch()} />
      ) : !data || data.length === 0 ? (
        <EmptyState
          eyebrow="No studies"
          title="Measure the judge."
          description="Start one from apps/api with: uv run python scripts/judge_study.py run"
        />
      ) : (
        <ul className="rounded-lg border border-border bg-card divide-y divide-border overflow-hidden fade-up">
          {data.map((s) => (
            <li key={s.id}>
              <Link
                href={`/studies/${s.id}`}
                className="group flex items-center gap-6 px-5 py-4 hover:bg-secondary/40 transition-colors"
              >
                <div className="flex-1 min-w-0">
                  <p className="font-medium truncate">{s.name}</p>
                  {s.question && (
                    <p className="mt-1 text-sm text-muted-foreground">
                      {s.question}
                    </p>
                  )}
                  <p className="mt-1.5 text-xs text-muted-foreground font-mono">
                    {s.run_count} {s.run_count === 1 ? "run" : "runs"} ·{" "}
                    {formatDateTime(s.created_at)}
                  </p>
                </div>
                <ArrowRight className="h-4 w-4 text-muted-foreground group-hover:text-foreground group-hover:translate-x-0.5 transition-all" />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

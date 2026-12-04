"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { QueryError } from "@/components/query-error";
import { AgentsRetirementBanner } from "@/components/retirement-notice";
import { RowLink, RowList } from "@/components/row-link";
import { ListSkeleton } from "@/components/skeleton";
import { StatStrip } from "@/components/stat-strip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { Agent } from "@/lib/types";

export default function AgentsPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["agents"],
    queryFn: () => api<Agent[]>("/api/v1/agents"),
  });

  const uniqueModels = new Set((data ?? []).map((a) => a.model)).size;

  return (
    <div>
      <PageHeader
        title="Agents"
        blurb="A prompt and a model: the thing a run scores."
        action={
          <Button asChild variant="primary">
            <Link href="/agents/new">New agent</Link>
          </Button>
        }
      />

      {isLoading ? (
        <ListSkeleton />
      ) : error ? (
        <QueryError error={error} what="agents" onRetry={() => refetch()} />
      ) : data && data.length === 0 ? (
        <EmptyState
          title="No agents yet"
          description="An agent is a system prompt and a model. Two come with the SMS demo data."
          action={
            <Button asChild variant="primary">
              <Link href="/agents/new">New agent</Link>
            </Button>
          }
        />
      ) : (
        <>
          <AgentsRetirementBanner />
          <StatStrip
            items={[
              {
                label: data && data.length === 1 ? "agent" : "agents",
                value: data?.length ?? 0,
              },
              {
                label: uniqueModels === 1 ? "model" : "models",
                value: uniqueModels,
              },
            ]}
          />
          <RowList>
            {data?.map((a) => (
              <RowLink key={a.id} href={`/agents/${a.id}`}>
                <div className="flex-1 min-w-0">
                  <div className="flex items-baseline gap-3 flex-wrap">
                    <span className="font-medium text-base">{a.name}</span>
                    <span className="font-mono text-[11px] text-muted-foreground bg-secondary px-1.5 py-0.5 rounded">
                      {a.model}
                    </span>
                    {a.kind === "external" && (
                      <Badge
                        variant="outline"
                        className="px-1.5 py-0 text-[10px]"
                      >
                        imported
                      </Badge>
                    )}
                  </div>
                  <p className="mt-1.5 text-sm text-muted-foreground line-clamp-1">
                    {a.kind === "external"
                      ? `A label for imported outputs${a.provider ? ` from ${a.provider}` : ""}. EvalLab never calls it.`
                      : a.system_prompt}
                  </p>
                </div>
                <div
                  className={
                    a.kind === "external"
                      ? "hidden"
                      : "hidden md:flex items-center gap-5 text-xs text-muted-foreground whitespace-nowrap"
                  }
                >
                  <span>
                    <span className="font-mono tabular-nums text-foreground">
                      {a.temperature.toFixed(1)}
                    </span>{" "}
                    <span>temperature</span>
                  </span>
                  <span>
                    <span className="font-mono tabular-nums text-foreground">
                      {a.max_tokens}
                    </span>{" "}
                    <span>max tokens</span>
                  </span>
                  <span className="font-mono">
                    {formatDateTime(a.created_at)}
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

"use client";

import { useMutation } from "@tanstack/react-query";
import {
  CircleCheck,
  CircleX,
  Download,
  Info,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { downloadFile } from "@/lib/download";
import type { Swap, SwapFlipCase, SwapVerification } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Cases whose pass/fail changed, the ones the candidate lost first. */
export function FlipList({ cases }: { cases: SwapFlipCase[] }) {
  if (cases.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No case changed between pass and fail.
      </p>
    );
  }
  return (
    <div className="space-y-6">
      <FlipGroup
        title="Passed before, failed now"
        cases={cases.filter((c) => c.outcome === "to_fail")}
      />
      <FlipGroup
        title="Failed before, passed now"
        cases={cases.filter((c) => c.outcome === "to_pass")}
      />
    </div>
  );
}

function FlipGroup({ title, cases }: { title: string; cases: SwapFlipCase[] }) {
  return (
    <div className="space-y-2">
      <p className="text-sm font-medium">
        {title}{" "}
        <span className="font-mono tabular-nums text-muted-foreground">
          {cases.length}
        </span>
      </p>
      {cases.length === 0 ? (
        <p className="text-sm text-muted-foreground">None.</p>
      ) : (
        <ol className="divide-y divide-border rounded-md border border-border">
          {cases.map((c) => (
            <li key={c.case_id} className="flex gap-4 p-3 break-inside-avoid">
              <span className="w-10 shrink-0 pt-0.5 font-mono text-xs tabular-nums text-muted-foreground">
                #{c.position ?? "?"}
              </span>
              <div className="min-w-0 flex-1 space-y-1.5">
                <p className="line-clamp-3 whitespace-pre-wrap break-words text-sm print:line-clamp-none">
                  {c.input ?? "This case's text is not in the frozen copy."}
                </p>
                {c.category && (
                  <Badge variant="outline" className="px-1.5 py-0 text-[10px]">
                    {c.category}
                  </Badge>
                )}
              </div>
              <span className="shrink-0 font-mono text-sm tabular-nums">
                <span className="sr-only">Score </span>
                {c.baseline_score ?? "–"}
                <span aria-hidden className="mx-1 text-muted-foreground">
                  →
                </span>
                <span className="sr-only"> then </span>
                {c.candidate_score ?? "–"}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

const PART_LABEL: Record<string, string> = {
  cases: "case scores",
  pinned: "what was compared",
  settings_changed: "agent settings",
};

function partList(parts: string[]): string {
  return parts.map((p) => PART_LABEL[p] ?? p.replaceAll("_", " ")).join(", ");
}

function Note({
  icon: Icon,
  tone,
  children,
}: {
  icon: LucideIcon;
  tone?: "pass" | "fail";
  children: React.ReactNode;
}) {
  return (
    <div
      role="status"
      className={cn(
        "flex gap-2.5 rounded-md border p-3 text-sm",
        tone === "fail"
          ? "border-destructive/30 bg-destructive/[0.06]"
          : "border-border bg-secondary/50",
      )}
    >
      <Icon
        aria-hidden
        className={cn(
          "mt-0.5 h-4 w-4 shrink-0",
          tone === "pass" && "text-accent",
          tone === "fail" && "text-destructive",
        )}
      />
      <div className="min-w-0 space-y-1">{children}</div>
    </div>
  );
}

function VerifyResult({ v }: { v: SwapVerification }) {
  if (v.status === "matches") {
    return (
      <Note icon={CircleCheck} tone="pass">
        <p>
          Verified. Rebuilt from the stored scores just now, the report hashes
          to the same value.
        </p>
      </Note>
    );
  }
  if (v.status === "method_changed") {
    return (
      <Note icon={Info}>
        <p>
          This report was made by statistics method v{v.stored_method_version};
          the server now runs v{v.current_method_version}. The two cannot match
          bit for bit, so this report is neither confirmed nor contradicted.
        </p>
      </Note>
    );
  }
  const cases = v.changed_cases.map((p) => `#${p}`).join(", ");
  return (
    <Note icon={CircleX} tone="fail">
      <p>
        {v.recomputed_hash === v.stored_hash
          ? "Does not match. The stored scores still give this hash, but the stored report was edited after it was made."
          : "Does not match. The stored data now gives a different report."}
        {v.changed.length > 0 && ` Changed: ${partList(v.changed)}.`}
        {cases && ` Cases: ${cases}.`}
      </p>
      <p className="break-all font-mono text-xs text-muted-foreground">
        rebuilt {v.recomputed_hash}
      </p>
    </Note>
  );
}

/** The report hash, with the two ways to check it. */
export function ReportProof({ swap }: { swap: Swap }) {
  const [downloading, setDownloading] = useState(false);
  const verify = useMutation({
    mutationFn: () => api<SwapVerification>(`/api/v1/swaps/${swap.id}/verify`),
    onError: (e) => toast.error(e.message),
  });

  async function download() {
    setDownloading(true);
    try {
      await downloadFile(
        `/api/v1/swaps/${swap.id}/export?format=json`,
        `evallab-swap-${swap.id}.json`,
      );
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Download failed");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <section className="rounded-lg border border-border bg-card p-6 space-y-4 fade-up break-inside-avoid">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="eyebrow">Report hash</p>
        <div className="flex flex-wrap gap-2 print:hidden">
          <Button
            variant="secondary"
            size="sm"
            onClick={download}
            loading={downloading}
          >
            {!downloading && <Download aria-hidden className="h-3.5 w-3.5" />}
            Download JSON
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => verify.mutate()}
            loading={verify.isPending}
          >
            {!verify.isPending && (
              <ShieldCheck aria-hidden className="h-3.5 w-3.5" />
            )}
            Verify
          </Button>
        </div>
      </div>
      <p className="break-all font-mono text-sm">
        {swap.report_hash ?? "Not recorded"}
      </p>
      <p className="max-w-2xl text-sm text-muted-foreground">
        sha256 over the verdict, its numbers, every case&apos;s scores and what
        they were computed from, under statistics method v
        {swap.result.method.version}. The downloaded JSON is exactly the hashed
        bytes, so <code className="font-mono text-xs">sha256sum</code> of the
        file gives this value. Verify rebuilds the report from the stored scores
        now and compares.
      </p>
      {verify.data && <VerifyResult v={verify.data} />}
    </section>
  );
}

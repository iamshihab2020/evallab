"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import {
  EndpointFields,
  emptyEndpoint,
  endpointInput,
  type EndpointDraft,
} from "@/components/endpoint-fields";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import { JUDGE_MODELS } from "@/lib/models";
import type { EndpointInput, Run, RunDetail } from "@/lib/types";
import { useAccess } from "@/lib/use-access";

/**
 * Re-runs only the cases that errored or never ran, with the run's pinned
 * configuration. Shown for finished runs that have gaps.
 */
export function RetryCasesButton({ run }: { run: RunDetail }) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: (endpoint: EndpointInput | null) =>
      api<Run>(`/api/v1/runs/${run.id}/retry`, {
        method: "POST",
        ...(endpoint ? { body: JSON.stringify({ endpoint }) } : {}),
      }),
    onSuccess: (updated) => {
      const n = updated.total_cases - updated.completed_cases;
      toast.success(`Retrying ${n} ${n === 1 ? "case" : "cases"}`);
      queryClient.invalidateQueries({ queryKey: ["runs"] });
    },
    onError: (e) => toast.error(e.message),
  });

  const finished = run.status === "completed" || run.status === "failed";
  const hasGaps =
    run.status === "failed" ||
    run.errored_cases > 0 ||
    run.completed_cases < run.total_cases;
  if (!finished || !hasGaps) return null;

  const label =
    run.errored_cases > 0
      ? `Retry ${run.errored_cases} errored`
      : "Retry unscored cases";
  // The key for a custom endpoint was not kept, so the retry asks for it.
  if (run.origin === "executed" && run.agent_endpoint) {
    return (
      <RetryWithKeyDialog
        address={run.agent_endpoint}
        label={label}
        pending={mutation.isPending}
        onRetry={(endpoint, done) =>
          mutation.mutate(endpoint, { onSuccess: done })
        }
      />
    );
  }

  return (
    <Button
      variant="outline"
      loading={mutation.isPending}
      onClick={() => mutation.mutate(null)}
      title="Re-run only the cases that errored or never ran"
    >
      {label}
    </Button>
  );
}

function RetryWithKeyDialog({
  address,
  label,
  pending,
  onRetry,
}: {
  address: string;
  label: string;
  pending: boolean;
  onRetry: (endpoint: EndpointInput, done: () => void) => void;
}) {
  const { privateEndpoints } = useAccess();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<EndpointDraft>(() => ({
    ...emptyEndpoint(false),
    base_url: address,
  }));
  const [problem, setProblem] = useState<string | null>(null);

  function close() {
    setOpen(false);
    setDraft((d) => ({ ...d, api_key: "" }));
    setProblem(null);
  }

  return (
    <Dialog open={open} onOpenChange={(v) => (v ? setOpen(true) : close())}>
      <DialogTrigger asChild>
        <Button
          variant="outline"
          title="Re-run only the cases that errored or never ran"
        >
          {label}
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{label}</DialogTitle>
          <DialogDescription>
            This run called its agent at its own endpoint. The key was used for
            the run and then dropped, so give it again to retry.
          </DialogDescription>
        </DialogHeader>
        <EndpointFields
          idPrefix="retry-endpoint"
          value={draft}
          onChange={setDraft}
          privateOk={privateEndpoints}
          fixedUrl={address}
        />
        {problem && (
          <p role="alert" className="text-sm text-destructive">
            {problem}
          </p>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button
            loading={pending}
            onClick={() => {
              const parsed = endpointInput(draft);
              if (typeof parsed === "string") return setProblem(parsed);
              setProblem(null);
              onRetry(parsed, close);
            }}
          >
            Retry
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Scores this run's stored outputs again with another judge, as a new run.
 * The agent is not called, so any score difference between the two runs is
 * the judges'.
 */
export function RejudgeDialog({ run }: { run: RunDetail }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [judge, setJudge] = useState(
    () => JUDGE_MODELS.find((m) => m !== run.judge_model) ?? JUDGE_MODELS[0],
  );
  const scorable = run.case_results.filter((c) => c.agent_output).length;

  const mutation = useMutation({
    mutationFn: () =>
      api<Run>(`/api/v1/runs/${run.id}/rejudge`, {
        method: "POST",
        body: JSON.stringify({ judge_model: judge }),
      }),
    onSuccess: (created) => {
      setOpen(false);
      toast.success("Re-judge started");
      // The new run belongs in the runs list, and a study counts its re-judges.
      queryClient.invalidateQueries({ queryKey: ["runs"] });
      queryClient.invalidateQueries({ queryKey: ["studies"] });
      router.push(`/runs/${created.id}`);
    },
    onError: (e) => toast.error(e.message),
  });

  if (run.status !== "completed") return null;

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline">Re-judge</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Re-judge this run</DialogTitle>
          <DialogDescription>
            Scores this run’s {scorable} stored outputs again with the judge you
            pick, as a new run. The agent isn’t called, so it costs {scorable}{" "}
            judge calls. Compare the two runs to see how far the judges agree.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label htmlFor="rejudge-model">Judge model</Label>
          <Select value={judge} onValueChange={setJudge}>
            <SelectTrigger id="rejudge-model" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {JUDGE_MODELS.map((m) => (
                <SelectItem key={m} value={m}>
                  <span className="font-mono">{m}</span>
                  {m === run.judge_model && (
                    <span className="text-muted-foreground">
                      {" "}
                      · this run&apos;s judge (tests consistency)
                    </span>
                  )}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button
            loading={mutation.isPending}
            disabled={scorable === 0}
            onClick={() => mutation.mutate()}
          >
            Start re-judge
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

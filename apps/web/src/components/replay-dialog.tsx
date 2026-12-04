"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { toast } from "sonner";

import {
  EndpointFields,
  emptyEndpoint,
  endpointInput,
  type EndpointDraft,
} from "@/components/endpoint-fields";
import { SegmentedControl } from "@/components/segmented-control";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import type { AgentVersion, Run, RunDetail, RunReplayInput } from "@/lib/types";
import { useAccess } from "@/lib/use-access";

type Where = "endpoint" | "groq";

/**
 * The replay dialog, opened already filled in when the page was reached from
 * a retirement banner's "Start a swap" (``?replay=<model>&via=groq``).
 */
export function ReplayDialog({ run }: { run: RunDetail }) {
  return (
    // useSearchParams needs a Suspense boundary on a prerendered route.
    <Suspense fallback={<ReplayDialogBody run={run} />}>
      <ReplayFromLink run={run} />
    </Suspense>
  );
}

function ReplayFromLink({ run }: { run: RunDetail }) {
  const searchParams = useSearchParams();
  const router = useRouter();
  const model = searchParams.get("replay");
  const via = searchParams.get("via");
  return (
    <ReplayDialogBody
      run={run}
      initialModel={model}
      initialWhere={via === "groq" || via === "endpoint" ? via : null}
      // Drop the query on close, so a reload does not reopen the dialog.
      onClose={
        model
          ? () => router.replace(`/runs/${run.id}`, { scroll: false })
          : undefined
      }
    />
  );
}

/**
 * Runs a run's inputs through a candidate model. Only the candidate is called:
 * this run's outputs stay the baseline, and the new run uses the same frozen
 * cases, judge and rubric so the two can form a swap.
 */
function ReplayDialogBody({
  run,
  initialModel = null,
  initialWhere = null,
  onClose,
}: {
  run: RunDetail;
  initialModel?: string | null;
  initialWhere?: Where | null;
  onClose?: () => void;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { readOnly, customEndpoints, privateEndpoints } = useAccess();
  const [open, setOpen] = useState(() => Boolean(initialModel));
  const [name, setName] = useState("");
  const [model, setModel] = useState(initialModel ?? "");
  // null until edited: then the source version's own settings show through.
  const [prompt, setPrompt] = useState<string | null>(null);
  const [temperature, setTemperature] = useState<string | null>(null);
  const [maxTokens, setMaxTokens] = useState<string | null>(null);
  const [where, setWhere] = useState<Where>(initialWhere ?? "endpoint");
  // null until edited, so the default address follows the server's settings,
  // which may load after this dialog opens.
  const [endpoint, setEndpoint] = useState<EndpointDraft | null>(null);
  const endpointDraft = endpoint ?? emptyEndpoint(privateEndpoints);
  const [problem, setProblem] = useState<string | null>(null);

  const imported = run.origin === "imported";
  // A run EvalLab called has a prompt to start from: its pinned version's.
  const versions = useQuery({
    queryKey: ["agents", run.agent_id, "versions"],
    queryFn: () =>
      api<AgentVersion[]>(`/api/v1/agents/${run.agent_id}/versions`),
    enabled: open && !imported,
  });
  const source = imported
    ? undefined
    : versions.data?.find((v) => v.id === run.agent_version_id);
  const promptValue = prompt ?? source?.system_prompt ?? "";
  const temperatureValue = temperature ?? String(source?.temperature ?? 0);
  const maxTokensValue = maxTokens ?? String(source?.max_tokens ?? 512);

  const viaEndpoint = customEndpoints && where === "endpoint";

  const mutation = useMutation({
    mutationFn: (body: RunReplayInput) =>
      api<Run>(`/api/v1/runs/${run.id}/replay`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: (created) => {
      setOpen(false);
      setEndpoint((d) => (d ? { ...d, api_key: "" } : d));
      setProblem(null);
      toast.success("Replay started");
      queryClient.invalidateQueries({ queryKey: ["runs"] });
      queryClient.invalidateQueries({ queryKey: ["agents"] });
      queryClient.invalidateQueries({ queryKey: ["retirements"] });
      router.push(`/runs/${created.id}`);
    },
    onError: (e) => setProblem(e.message),
  });

  function close() {
    setOpen(false);
    // The key goes when the dialog does.
    setEndpoint((d) => (d ? { ...d, api_key: "" } : d));
    setProblem(null);
    onClose?.();
  }

  function submit() {
    const temp = Number(temperatureValue);
    const tokens = Number(maxTokensValue);
    if (!model.trim()) return setProblem("Name the candidate's model.");
    if (!promptValue.trim())
      return setProblem("Give the candidate a system prompt.");
    if (!(temp >= 0 && temp <= 2)) {
      return setProblem("Temperature must be from 0 to 2.");
    }
    if (!Number.isInteger(tokens) || tokens < 1 || tokens > 8192) {
      return setProblem("Max tokens must be a whole number from 1 to 8,192.");
    }
    let body: RunReplayInput["endpoint"] = null;
    if (viaEndpoint) {
      const parsed = endpointInput(endpointDraft);
      if (typeof parsed === "string") return setProblem(parsed);
      body = parsed;
    }
    setProblem(null);
    mutation.mutate({
      name: name.trim() || null,
      system_prompt: promptValue,
      model: model.trim(),
      temperature: temp,
      max_tokens: tokens,
      endpoint: body,
    });
  }

  // An imported run can be replayed while it is still being judged; a run
  // EvalLab called is replayed once it has finished.
  if (readOnly || (!imported && run.status !== "completed")) return null;

  return (
    <Dialog open={open} onOpenChange={(v) => (v ? setOpen(true) : close())}>
      <DialogTrigger asChild>
        <Button variant="outline">Replay against a candidate</Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Replay against a candidate</DialogTitle>
          <DialogDescription>
            Sends this run&apos;s {run.total_cases} recorded inputs to a
            candidate model. The {imported ? "imported outputs" : "outputs"}{" "}
            from {run.agent_name} stay the baseline, so only the candidate is
            called. Its replies are scored by the same judge ({run.judge_model})
            and rubric, so the two runs can form a swap.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="replay-model">Model</Label>
              <Input
                id="replay-model"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="llama3.2:3b"
                spellCheck={false}
                className="font-mono"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="replay-name">
                Name{" "}
                <span className="font-normal text-muted-foreground">
                  (defaults to the model)
                </span>
              </Label>
              <Input
                id="replay-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="replay-prompt">System prompt</Label>
            <Textarea
              id="replay-prompt"
              value={promptValue}
              onChange={(e) => setPrompt(e.target.value)}
              rows={4}
            />
            {source && (
              <p className="text-xs text-muted-foreground">
                Filled in from {run.agent_name} v{source.version}, the version
                this run used.
              </p>
            )}
          </div>
          <div className="grid grid-cols-2 gap-4 sm:max-w-sm">
            <div className="space-y-1.5">
              <Label htmlFor="replay-temp">Temperature</Label>
              <Input
                id="replay-temp"
                type="number"
                min={0}
                max={2}
                step={0.1}
                value={temperatureValue}
                onChange={(e) => setTemperature(e.target.value)}
                className="font-mono"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="replay-tokens">Max tokens</Label>
              <Input
                id="replay-tokens"
                type="number"
                min={1}
                max={8192}
                value={maxTokensValue}
                onChange={(e) => setMaxTokens(e.target.value)}
                className="font-mono"
              />
            </div>
          </div>

          <div className="space-y-3 border-t border-border pt-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="eyebrow">Endpoint</p>
              {customEndpoints && (
                <SegmentedControl
                  label="Where to call the candidate"
                  value={where}
                  onChange={setWhere}
                  options={[
                    { value: "endpoint", label: "OpenAI-compatible" },
                    { value: "groq", label: "Groq" },
                  ]}
                />
              )}
            </div>
            {viaEndpoint ? (
              <EndpointFields
                idPrefix="replay-endpoint"
                value={endpointDraft}
                onChange={setEndpoint}
                privateOk={privateEndpoints}
              />
            ) : (
              <p className="text-sm text-muted-foreground">
                {customEndpoints
                  ? "The candidate is called on Groq, like any other run."
                  : "This server calls models on Groq only (custom endpoints are off), so the candidate must be a Groq model."}
              </p>
            )}
          </div>

          {problem && (
            <p role="alert" className="text-sm text-destructive">
              {problem}
            </p>
          )}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button loading={mutation.isPending} onClick={submit}>
            Start replay
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

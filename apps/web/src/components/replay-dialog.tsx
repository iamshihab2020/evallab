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
import type { Run, RunDetail, RunReplayInput } from "@/lib/types";
import { useAccess } from "@/lib/use-access";

type Where = "endpoint" | "groq";

/**
 * Runs an imported run's inputs through a candidate model. Only the candidate
 * is called: the imported outputs stay the baseline, and the new run uses the
 * same judge and rubric so the two can form a swap.
 */
export function ReplayDialog({ run }: { run: RunDetail }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { readOnly, customEndpoints, privateEndpoints } = useAccess();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [model, setModel] = useState("");
  const [prompt, setPrompt] = useState("");
  const [temperature, setTemperature] = useState("0");
  const [maxTokens, setMaxTokens] = useState("512");
  const [where, setWhere] = useState<Where>("endpoint");
  const [endpoint, setEndpoint] = useState<EndpointDraft>(() =>
    emptyEndpoint(false),
  );
  const [problem, setProblem] = useState<string | null>(null);

  const viaEndpoint = customEndpoints && where === "endpoint";

  const mutation = useMutation({
    mutationFn: (body: RunReplayInput) =>
      api<Run>(`/api/v1/runs/${run.id}/replay`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: (created) => {
      close();
      toast.success("Replay started");
      queryClient.invalidateQueries({ queryKey: ["runs"] });
      queryClient.invalidateQueries({ queryKey: ["agents"] });
      router.push(`/runs/${created.id}`);
    },
    onError: (e) => setProblem(e.message),
  });

  function close() {
    setOpen(false);
    // The key goes when the dialog does.
    setEndpoint((d) => ({ ...d, api_key: "" }));
    setProblem(null);
  }

  function submit() {
    const temp = Number(temperature);
    const tokens = Number(maxTokens);
    if (!model.trim()) return setProblem("Name the candidate's model.");
    if (!prompt.trim())
      return setProblem("Give the candidate a system prompt.");
    if (!(temp >= 0 && temp <= 2)) {
      return setProblem("Temperature must be from 0 to 2.");
    }
    if (!Number.isInteger(tokens) || tokens < 1 || tokens > 8192) {
      return setProblem("Max tokens must be a whole number from 1 to 8,192.");
    }
    let body: RunReplayInput["endpoint"] = null;
    if (viaEndpoint) {
      const parsed = endpointInput(endpoint);
      if (typeof parsed === "string") return setProblem(parsed);
      body = parsed;
    }
    setProblem(null);
    mutation.mutate({
      name: name.trim() || null,
      system_prompt: prompt,
      model: model.trim(),
      temperature: temp,
      max_tokens: tokens,
      endpoint: body,
    });
  }

  if (run.origin !== "imported" || readOnly) return null;

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (v) {
          setOpen(true);
          setEndpoint((d) =>
            d.base_url ? d : emptyEndpoint(privateEndpoints),
          );
        } else close();
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline">Replay against a candidate</Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Replay against a candidate</DialogTitle>
          <DialogDescription>
            Sends this run&apos;s {run.total_cases} recorded inputs to a
            candidate model. The imported outputs from {run.agent_name} stay the
            baseline, so only the candidate is called. Its replies are scored by
            the same judge ({run.judge_model}) and rubric, so the two runs can
            form a swap.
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
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              rows={4}
            />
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
                value={temperature}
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
                value={maxTokens}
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
                value={endpoint}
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

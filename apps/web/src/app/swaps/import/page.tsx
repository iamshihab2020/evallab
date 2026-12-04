"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, FileWarning } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { DEFAULT_MODEL, JUDGE_MODELS, modelName } from "@/lib/models";
import type { ImportResult } from "@/lib/types";

// Mirrors apps/api/src/services/importer.py. The server checks again; these
// only save a round trip.
const MAX_FILE_BYTES = 2 * 1024 * 1024;
const MAX_ROWS = 300;
// The runner's own cap, in requests a minute (services/llm.py).
const REQUESTS_PER_MINUTE = 28;

const schema = z
  .object({
    name: z.string().trim().min(1, "Give the comparison a name"),
    baseline_label: z.string().trim().min(1, "Name the model in use today"),
    baseline_provider: z.string().optional(),
    candidate_label: z
      .string()
      .trim()
      .min(1, "Name the model you are considering"),
    candidate_provider: z.string().optional(),
    domain_context: z.string().optional(),
    judge_model: z.string().min(1),
  })
  .refine(
    (v) =>
      v.baseline_label.trim().toLowerCase() !==
      v.candidate_label.trim().toLowerCase(),
    {
      path: ["candidate_label"],
      message: "Use a different label from the baseline",
    },
  );

type FormValues = z.infer<typeof schema>;

const JSONL_EXAMPLE = `{"input": "Where is my order 1182?", "expected_behavior": "Gives the tracking status and a delivery date.", "category": "orders", "baseline_output": "Your order shipped Monday.", "candidate_output": "Order 1182 is in transit."}`;

const CSV_EXAMPLE = `input,expected_behavior,category,baseline_output,candidate_output
"Where is my order 1182?","Gives the tracking status and a delivery date.",orders,"Your order shipped Monday.","Order 1182 is in transit."`;

export default function ImportOutputsPage() {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);

  const {
    register,
    handleSubmit,
    control,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { judge_model: DEFAULT_MODEL },
  });

  const importMutation = useMutation({
    mutationFn: (values: FormValues) => {
      const body = new FormData();
      body.set("file", file as File);
      for (const [key, value] of Object.entries(values)) {
        const text = typeof value === "string" ? value.trim() : "";
        if (text) body.set(key, text);
      }
      return api<ImportResult>("/api/v1/imports", { method: "POST", body });
    },
    onSuccess: (r) => {
      setResult(r);
      if (r.created) {
        queryClient.invalidateQueries({ queryKey: ["runs"] });
        queryClient.invalidateQueries({ queryKey: ["test-sets"] });
        queryClient.invalidateQueries({ queryKey: ["agents"] });
        toast.success(`Imported ${r.cases} cases. Judging has started.`);
      }
    },
    onError: (e) => toast.error(e.message),
  });

  function pickFile(next: File | null) {
    setResult(null);
    setFile(next);
    if (next && next.size > MAX_FILE_BYTES) {
      setFileError("The file is over 2 MB. Split it and import it in parts.");
    } else {
      setFileError(null);
    }
  }

  function submit(values: FormValues) {
    if (!file) {
      setFileError("Choose a .jsonl or .csv file.");
      return;
    }
    if (fileError) return;
    importMutation.mutate(values);
  }

  if (result?.created) {
    return <ImportStarted result={result} onAnother={() => setResult(null)} />;
  }

  return (
    <div>
      <PageHeader
        back={{ href: "/runs", label: "Runs" }}
        eyebrow={
          <>
            <Link
              href="/runs"
              className="hover:text-foreground transition-colors"
            >
              Runs
            </Link>
            <span className="mx-1.5 opacity-40">/</span>
            <span>Import outputs</span>
          </>
        }
        title="Import outputs"
        blurb="Compare two models you already have outputs for. Neither model is called: the outputs come from your file and only the judge scores them."
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        <form
          onSubmit={handleSubmit(submit)}
          className="lg:col-span-2 space-y-6 rounded-lg border border-border bg-card p-6 fade-up"
          noValidate
        >
          <div className="space-y-2">
            <Label htmlFor="file">File</Label>
            <Input
              id="file"
              type="file"
              accept=".jsonl,.ndjson,.csv,application/json,text/csv"
              onChange={(e) => pickFile(e.target.files?.[0] ?? null)}
              aria-invalid={fileError ? true : undefined}
              aria-describedby="file-help"
            />
            <p id="file-help" className="text-xs text-muted-foreground">
              JSONL or CSV, up to {MAX_ROWS} rows and 2 MB. The format is on the
              right.
            </p>
            {fileError && (
              <p role="alert" className="text-sm text-destructive">
                {fileError}
              </p>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="name">Name</Label>
            <Input
              id="name"
              placeholder="e.g. Support bot: gpt-4o vs gpt-5.1"
              {...register("name")}
            />
            {errors.name && (
              <p className="text-sm text-destructive">{errors.name.message}</p>
            )}
            <p className="text-xs text-muted-foreground">
              Becomes the name of a new test set holding the file&apos;s cases.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <fieldset className="space-y-3 rounded-md border border-border p-4">
              <legend className="px-1 text-sm font-medium">Baseline</legend>
              <p className="text-xs text-muted-foreground">
                The model in use today. Its outputs are the{" "}
                <span className="font-mono">baseline_output</span> column.
              </p>
              <div className="space-y-2">
                <Label htmlFor="baseline_label">Model or label</Label>
                <Input
                  id="baseline_label"
                  placeholder="e.g. gpt-4o"
                  {...register("baseline_label")}
                />
                {errors.baseline_label && (
                  <p className="text-sm text-destructive">
                    {errors.baseline_label.message}
                  </p>
                )}
              </div>
              <div className="space-y-2">
                <Label htmlFor="baseline_provider">Provider (optional)</Label>
                <Input
                  id="baseline_provider"
                  placeholder="e.g. openai"
                  {...register("baseline_provider")}
                />
              </div>
            </fieldset>

            <fieldset className="space-y-3 rounded-md border border-border p-4">
              <legend className="px-1 text-sm font-medium">Candidate</legend>
              <p className="text-xs text-muted-foreground">
                The model you are considering. Its outputs are the{" "}
                <span className="font-mono">candidate_output</span> column.
              </p>
              <div className="space-y-2">
                <Label htmlFor="candidate_label">Model or label</Label>
                <Input
                  id="candidate_label"
                  placeholder="e.g. gpt-5.1"
                  {...register("candidate_label")}
                />
                {errors.candidate_label && (
                  <p className="text-sm text-destructive">
                    {errors.candidate_label.message}
                  </p>
                )}
              </div>
              <div className="space-y-2">
                <Label htmlFor="candidate_provider">Provider (optional)</Label>
                <Input
                  id="candidate_provider"
                  placeholder="e.g. openai"
                  {...register("candidate_provider")}
                />
              </div>
            </fieldset>
          </div>

          <div className="space-y-2">
            <Label htmlFor="domain_context">Domain context (optional)</Label>
            <Textarea
              id="domain_context"
              rows={3}
              placeholder="One or two sentences on what the model does, e.g. 'An SMS support agent for an online shop.' The judge reads it."
              {...register("domain_context")}
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="judge_model">Judge</Label>
            <Controller
              control={control}
              name="judge_model"
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id="judge_model" className="w-full sm:w-72">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {JUDGE_MODELS.map((m) => (
                      <SelectItem key={m} value={m}>
                        {modelName(m)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            />
            <p className="text-xs text-muted-foreground">
              Scores both sides with the same rubric, so the two runs can be
              compared.
            </p>
          </div>

          {result && !result.created && <RowErrors errors={result.errors} />}

          <div className="flex items-center gap-2 pt-2">
            <Button
              type="submit"
              variant="primary"
              size="lg"
              loading={importMutation.isPending}
            >
              Import and judge
            </Button>
            <Button type="button" variant="ghost" size="lg" asChild>
              <Link href="/runs">Cancel</Link>
            </Button>
          </div>
        </form>

        <FormatHelp />
      </div>
    </div>
  );
}

function RowErrors({ errors }: { errors: ImportResult["errors"] }) {
  return (
    <div
      role="alert"
      className="rounded-md border border-destructive/40 bg-destructive/5 p-4 space-y-3"
    >
      <div className="flex items-start gap-2">
        <FileWarning aria-hidden className="mt-0.5 h-4 w-4 text-destructive" />
        <p className="text-sm">
          Nothing was imported.{" "}
          {errors.length === 1 ? "One row has" : `${errors.length} rows have`} a
          problem; fix the file and upload it again.
        </p>
      </div>
      <div className="max-h-72 overflow-auto rounded border border-border bg-background">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-secondary text-left text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 font-normal w-20">
                Row
              </th>
              <th scope="col" className="px-3 py-2 font-normal">
                Problem
              </th>
            </tr>
          </thead>
          <tbody>
            {errors.map((e) => (
              <tr
                key={`${e.row}-${e.message}`}
                className="border-t border-border"
              >
                <td className="px-3 py-2 font-mono tabular-nums align-top">
                  {e.row}
                </td>
                <td className="px-3 py-2">{e.message}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">
        For JSONL the row is the line number. For CSV the header is row 1.
      </p>
    </div>
  );
}

function ImportStarted({
  result,
  onAnother,
}: {
  result: ImportResult;
  onAnother: () => void;
}) {
  const calls = result.cases * 2;
  const minutes = Math.max(1, Math.ceil(calls / REQUESTS_PER_MINUTE));
  return (
    <div>
      <PageHeader
        back={{ href: "/runs", label: "Runs" }}
        title="Judging has started"
        blurb={`${result.cases} cases imported as two runs. The judge makes ${calls} calls, which takes about ${minutes} minute${minutes === 1 ? "" : "s"} on the free tier.`}
      />
      <section className="rounded-lg border border-border bg-card p-6 space-y-5 fade-up">
        <div className="flex items-start gap-3">
          <CircleCheck aria-hidden className="mt-0.5 h-5 w-5 text-accent" />
          <p className="text-sm text-muted-foreground">
            Both runs score the same frozen copy of the cases with the same
            judge and rubric. Open either to watch progress. Once both finish,
            decide the swap or compare them case by case.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link href={`/runs/${result.baseline_run_id}`}>Baseline run</Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href={`/runs/${result.candidate_run_id}`}>Candidate run</Link>
          </Button>
          <Button asChild variant="primary">
            <Link
              href={`/swaps/new?baseline=${result.baseline_run_id}&candidate=${result.candidate_run_id}`}
            >
              Decide the swap
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link
              href={`/compare?a=${result.baseline_run_id}&b=${result.candidate_run_id}`}
            >
              Compare them
            </Link>
          </Button>
          <Button type="button" variant="ghost" onClick={onAnother}>
            Import another file
          </Button>
        </div>
      </section>
    </div>
  );
}

function FormatHelp() {
  return (
    <aside
      className="space-y-4 fade-up self-start lg:sticky lg:top-20 min-w-0"
      style={{ animationDelay: "120ms" }}
    >
      <div className="rounded-lg border border-border bg-card p-5 space-y-3">
        <p className="eyebrow">One row per case</p>
        <ul className="text-sm text-muted-foreground space-y-1.5">
          <li>
            <span className="font-mono text-xs text-foreground">input</span>{" "}
            what the user sent
          </li>
          <li>
            <span className="font-mono text-xs text-foreground">
              expected_behavior
            </span>{" "}
            what a good answer does (or{" "}
            <span className="font-mono text-xs">label</span>)
          </li>
          <li>
            <span className="font-mono text-xs text-foreground">
              baseline_output
            </span>{" "}
            today&apos;s model&apos;s answer
          </li>
          <li>
            <span className="font-mono text-xs text-foreground">
              candidate_output
            </span>{" "}
            the new model&apos;s answer
          </li>
          <li>
            <span className="font-mono text-xs text-foreground">category</span>{" "}
            optional, for per-category results
          </li>
        </ul>
      </div>
      <div className="rounded-lg border border-border bg-card p-5 space-y-3 min-w-0">
        <p className="eyebrow">JSONL</p>
        <pre className="overflow-x-auto rounded bg-secondary p-3 text-[11px] leading-relaxed whitespace-pre-wrap break-all">
          {JSONL_EXAMPLE}
        </pre>
        <p className="eyebrow pt-1">CSV</p>
        <pre className="overflow-x-auto rounded bg-secondary p-3 text-[11px] leading-relaxed whitespace-pre-wrap break-all">
          {CSV_EXAMPLE}
        </pre>
      </div>
      <div className="rounded-lg border border-border bg-card p-5 space-y-2 text-sm text-muted-foreground">
        <p className="eyebrow">Limits</p>
        <p>
          Up to {MAX_ROWS} rows, 2 MB, and 8,000 characters per field. Each row
          costs two judge calls; {MAX_ROWS} rows take about{" "}
          {Math.ceil((MAX_ROWS * 2) / REQUESTS_PER_MINUTE)} minutes.
        </p>
        <p>
          If any row has a problem, nothing is imported and every problem is
          listed.
        </p>
      </div>
    </aside>
  );
}

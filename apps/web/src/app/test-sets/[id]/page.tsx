"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import {
  CopyButton,
  CopyButtonIcon,
} from "@animate-ui/react/primitives/buttons/copy";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Download } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { PageHeader } from "@/components/page-header";
import { SegmentedControl } from "@/components/segmented-control";
import { QueryError } from "@/components/query-error";
import { DetailSkeleton } from "@/components/skeleton";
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type {
  CSVUploadResult,
  TestCase,
  TestCaseCreateInput,
  TestSetDetail,
} from "@/lib/types";

const detailKey = (id: string) => ["test-sets", id];

export default function TestSetDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const router = useRouter();
  const queryClient = useQueryClient();

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: detailKey(id),
    queryFn: () => api<TestSetDetail>(`/api/v1/test-sets/${id}`),
  });

  const deleteSet = useMutation({
    mutationFn: () =>
      api<void>(`/api/v1/test-sets/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["test-sets"] });
      toast.success("Test set deleted");
      router.push("/test-sets");
    },
    onError: (e) => toast.error(e.message),
  });

  if (isLoading) {
    return <DetailSkeleton />;
  }
  if (error)
    return (
      <QueryError error={error} what="test set" onRetry={() => refetch()} />
    );
  if (!data) return null;

  return (
    <div>
      <PageHeader
        back={{ href: "/test-sets", label: "Test sets" }}
        eyebrow={
          <>
            <Link
              href="/test-sets"
              className="hover:text-foreground transition-colors"
            >
              Test sets
            </Link>
            <span className="mx-1.5 opacity-40">/</span>
            <span>{data.case_count} cases</span>
          </>
        }
        title={data.name}
        blurb={
          data.description ??
          `Created ${formatDateTime(data.created_at)} · edited ${formatDateTime(data.updated_at)}`
        }
        action={
          <div className="flex shrink-0 gap-2">
            <EditTestSetDialog testSet={data} />
            <DeleteTestSetDialog
              isPending={deleteSet.isPending}
              onConfirm={() => deleteSet.mutate()}
            />
          </div>
        }
      />
      <div className="space-y-6">
        {data.domain_context && (
          <div className="rounded-lg border border-border bg-card p-5 space-y-2 fade-up">
            <h2 className="eyebrow">Domain context</h2>
            <p className="text-sm text-muted-foreground leading-relaxed whitespace-pre-wrap">
              {data.domain_context}
            </p>
          </div>
        )}
        {data.output_schema && (
          <div className="rounded-lg border border-border bg-card p-5 space-y-2 fade-up">
            <h2 className="eyebrow">Output schema</h2>
            <p className="text-sm text-muted-foreground">
              Every output is checked against it, with no judge. Compare shows
              how often each run matches it.
            </p>
            <pre className="max-h-64 overflow-auto rounded-md bg-muted/40 p-3 font-mono text-xs">
              {JSON.stringify(data.output_schema, null, 2)}
            </pre>
          </div>
        )}
        <CasesView testSetId={id} testSetName={data.name} cases={data.cases} />
      </div>
    </div>
  );
}

// --- Cases view (table + raw CSV toggle + download) ---

function csvEscape(value: string | null | undefined): string {
  const s = value ?? "";
  if (/["\n,]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

function casesToCsv(cases: TestCase[]): string {
  const header = "input,category,expected_behavior";
  const rows = cases.map(
    (c) =>
      `${csvEscape(c.input)},${csvEscape(c.category)},${csvEscape(c.expected_behavior)}`,
  );
  return [header, ...rows].join("\n");
}

function CasesView({
  testSetId,
  testSetName,
  cases,
}: {
  testSetId: string;
  testSetName: string;
  cases: TestCase[];
}) {
  const [view, setView] = useState<"table" | "csv">("table");

  function downloadCsv() {
    const csv = casesToCsv(cases);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const slug = testSetName
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
    a.download = `${slug || "test-set"}-cases.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  const csvText = casesToCsv(cases);

  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div className="flex items-center gap-3">
          <h2 className="text-sm font-medium">Cases</h2>
          <SegmentedControl
            label="How to show the cases"
            value={view}
            onChange={setView}
            options={[
              { value: "table", label: "Table" },
              { value: "csv", label: "CSV" },
            ]}
          />
        </div>
        <div className="flex gap-2">
          <AddCaseDialog testSetId={testSetId} />
          <UploadCsvDialog testSetId={testSetId} />
          <Button
            variant="outline"
            onClick={downloadCsv}
            disabled={cases.length === 0}
          >
            <Download aria-hidden className="h-3.5 w-3.5" />
            Download CSV
          </Button>
        </div>
      </div>

      {cases.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          No cases yet. Add one, or upload a CSV to add many at once.
        </div>
      ) : view === "csv" ? (
        <div className="fade-up overflow-hidden rounded-lg border border-border bg-card">
          <div className="flex items-center justify-between border-b border-border px-4 py-2">
            <span className="text-xs text-muted-foreground">
              {cases.length} rows, 3 columns, UTF-8
            </span>
            <CopyButton
              content={csvText}
              className="inline-flex items-center gap-1.5 rounded-sm text-xs text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <CopyButtonIcon
                icon={<Copy className="h-3.5 w-3.5" />}
                copiedIcon={<Check className="h-3.5 w-3.5" />}
              />
              Copy
            </CopyButton>
          </div>
          <pre className="overflow-auto p-4 text-xs font-mono leading-relaxed max-h-[600px] whitespace-pre">
            {csvText}
          </pre>
        </div>
      ) : (
        <div className="fade-up overflow-hidden rounded-lg border border-border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-12">#</TableHead>
                <TableHead>Input</TableHead>
                <TableHead className="w-32">Category</TableHead>
                <TableHead>Expected behavior</TableHead>
                <TableHead className="w-28 text-right">
                  <span className="sr-only">Actions</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {cases.map((c) => (
                <TableRow key={c.id}>
                  <TableCell className="align-top font-mono tabular-nums text-muted-foreground">
                    {c.position}
                  </TableCell>
                  <TableCell className="max-w-md align-top whitespace-pre-wrap">
                    {c.input}
                  </TableCell>
                  <TableCell className="align-top font-mono text-xs text-muted-foreground">
                    {c.category ?? "—"}
                  </TableCell>
                  <TableCell className="max-w-md align-top whitespace-pre-wrap text-muted-foreground">
                    {c.expected_behavior}
                  </TableCell>
                  <TableCell className="align-top">
                    <div className="-mt-1.5 flex justify-end gap-1">
                      <EditCaseDialog testSetId={testSetId} testCase={c} />
                      <DeleteCaseButton testSetId={testSetId} testCase={c} />
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </section>
  );
}

// --- Edit test set ---

function isJsonObject(text: string): boolean {
  try {
    const value: unknown = JSON.parse(text);
    return typeof value === "object" && value !== null && !Array.isArray(value);
  } catch {
    return false;
  }
}

const editTestSetSchema = z.object({
  name: z.string().min(1).max(255),
  description: z.string().optional(),
  domain_context: z.string().optional(),
  output_schema: z
    .string()
    .optional()
    .refine((v) => !v?.trim() || isJsonObject(v), {
      message: "Not a JSON object. Leave it empty for no schema.",
    }),
});

const schemaText = (schema: TestSetDetail["output_schema"]) =>
  schema ? JSON.stringify(schema, null, 2) : "";
type EditTestSetValues = z.infer<typeof editTestSetSchema>;

function EditTestSetDialog({ testSet }: { testSet: TestSetDetail }) {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  const {
    register,
    handleSubmit,
    formState: { errors },
    reset,
  } = useForm<EditTestSetValues>({
    resolver: zodResolver(editTestSetSchema),
    defaultValues: {
      name: testSet.name,
      description: testSet.description ?? "",
      domain_context: testSet.domain_context ?? "",
      output_schema: schemaText(testSet.output_schema),
    },
  });

  const mutation = useMutation({
    mutationFn: (values: EditTestSetValues) =>
      api(`/api/v1/test-sets/${testSet.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: values.name,
          description: values.description || null,
          domain_context: values.domain_context || null,
          // Null removes the schema; the server refuses keywords it cannot check.
          output_schema: values.output_schema?.trim()
            ? JSON.parse(values.output_schema)
            : null,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: detailKey(testSet.id) });
      queryClient.invalidateQueries({ queryKey: ["test-sets"] });
      toast.success("Test set updated");
      setOpen(false);
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (o) {
          reset({
            name: testSet.name,
            description: testSet.description ?? "",
            domain_context: testSet.domain_context ?? "",
            output_schema: schemaText(testSet.output_schema),
          });
        }
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline">Edit</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Edit test set</DialogTitle>
        </DialogHeader>
        <form
          onSubmit={handleSubmit((v) => mutation.mutate(v))}
          className="space-y-4"
        >
          <div className="space-y-2">
            <Label htmlFor="edit-name">Name</Label>
            <Input id="edit-name" {...register("name")} />
            {errors.name && (
              <p className="text-sm text-destructive">{errors.name.message}</p>
            )}
          </div>
          <div className="space-y-2">
            <Label htmlFor="edit-description">Description</Label>
            <Textarea
              id="edit-description"
              rows={3}
              {...register("description")}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="edit-domain-context">Domain context</Label>
            <Textarea
              id="edit-domain-context"
              rows={4}
              placeholder="One or two sentences describing what this agent does. Helps the eval judge interpret tone and scope."
              {...register("domain_context")}
            />
            <p className="text-xs text-muted-foreground">
              Injected into judge / cluster / compare prompts.
            </p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="edit-output-schema">Output schema (optional)</Label>
            <Textarea
              id="edit-output-schema"
              rows={5}
              className="font-mono text-xs"
              placeholder='{"type": "object", "required": ["answer"]}'
              aria-invalid={errors.output_schema ? true : undefined}
              aria-describedby="edit-output-schema-help"
              {...register("output_schema")}
            />
            {errors.output_schema ? (
              <p className="text-sm text-destructive">
                {errors.output_schema.message}
              </p>
            ) : (
              <p
                id="edit-output-schema-help"
                className="text-xs text-muted-foreground"
              >
                A JSON schema every output is checked against. Supported: type,
                properties, required, items, enum and additionalProperties as
                true or false.
              </p>
            )}
          </div>
          <DialogFooter>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? "Saving…" : "Save"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// --- Delete test set ---

function DeleteTestSetDialog({
  isPending,
  onConfirm,
}: {
  isPending: boolean;
  onConfirm: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="destructive">Delete</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delete test set?</DialogTitle>
          <DialogDescription>
            This permanently removes the test set and all its cases. A test set
            that has runs can&apos;t be deleted until those runs are deleted.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button
            variant="destructive"
            onClick={onConfirm}
            disabled={isPending}
          >
            {isPending ? "Deleting…" : "Delete"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// --- Add case ---

const caseSchema = z.object({
  input: z.string().min(1, "Input is required"),
  category: z.string().optional(),
  expected_behavior: z.string().min(1, "Expected behavior is required"),
});
type CaseValues = z.infer<typeof caseSchema>;

function AddCaseDialog({ testSetId }: { testSetId: string }) {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CaseValues>({ resolver: zodResolver(caseSchema) });

  const mutation = useMutation({
    mutationFn: (values: CaseValues) => {
      const body: TestCaseCreateInput = {
        input: values.input,
        category: values.category || null,
        expected_behavior: values.expected_behavior,
      };
      return api<TestCase>(`/api/v1/test-sets/${testSetId}/cases`, {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: detailKey(testSetId) });
      toast.success("Case added");
      reset({ input: "", category: "", expected_behavior: "" });
      setOpen(false);
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline">Add case</Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Add case</DialogTitle>
        </DialogHeader>
        <form
          onSubmit={handleSubmit((v) => mutation.mutate(v))}
          className="space-y-4"
        >
          <div className="space-y-2">
            <Label htmlFor="add-input">Input</Label>
            <Textarea id="add-input" rows={3} {...register("input")} />
            {errors.input && (
              <p className="text-sm text-destructive">{errors.input.message}</p>
            )}
          </div>
          <div className="space-y-2">
            <Label htmlFor="add-category">Category (optional)</Label>
            <Input
              id="add-category"
              placeholder="refund, complaint, qa, …"
              {...register("category")}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="add-expected">Expected behavior</Label>
            <Textarea
              id="add-expected"
              rows={4}
              {...register("expected_behavior")}
            />
            {errors.expected_behavior && (
              <p className="text-sm text-destructive">
                {errors.expected_behavior.message}
              </p>
            )}
          </div>
          <DialogFooter>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? "Adding…" : "Add"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// --- Edit case ---

function EditCaseDialog({
  testSetId,
  testCase,
}: {
  testSetId: string;
  testCase: TestCase;
}) {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CaseValues>({
    resolver: zodResolver(caseSchema),
    defaultValues: {
      input: testCase.input,
      category: testCase.category ?? "",
      expected_behavior: testCase.expected_behavior,
    },
  });

  const mutation = useMutation({
    mutationFn: (values: CaseValues) =>
      api(`/api/v1/test-cases/${testCase.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          input: values.input,
          category: values.category || null,
          expected_behavior: values.expected_behavior,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: detailKey(testSetId) });
      toast.success("Case updated");
      setOpen(false);
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (o) {
          reset({
            input: testCase.input,
            category: testCase.category ?? "",
            expected_behavior: testCase.expected_behavior,
          });
        }
      }}
    >
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm">
          Edit
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Edit case</DialogTitle>
        </DialogHeader>
        <form
          onSubmit={handleSubmit((v) => mutation.mutate(v))}
          className="space-y-4"
        >
          <div className="space-y-2">
            <Label htmlFor={`edit-input-${testCase.id}`}>Input</Label>
            <Textarea
              id={`edit-input-${testCase.id}`}
              rows={3}
              {...register("input")}
            />
            {errors.input && (
              <p className="text-sm text-destructive">{errors.input.message}</p>
            )}
          </div>
          <div className="space-y-2">
            <Label htmlFor={`edit-category-${testCase.id}`}>Category</Label>
            <Input
              id={`edit-category-${testCase.id}`}
              {...register("category")}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor={`edit-expected-${testCase.id}`}>
              Expected behavior
            </Label>
            <Textarea
              id={`edit-expected-${testCase.id}`}
              rows={4}
              {...register("expected_behavior")}
            />
            {errors.expected_behavior && (
              <p className="text-sm text-destructive">
                {errors.expected_behavior.message}
              </p>
            )}
          </div>
          <DialogFooter>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? "Saving…" : "Save"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// --- Delete case ---

function DeleteCaseButton({
  testSetId,
  testCase,
}: {
  testSetId: string;
  testCase: TestCase;
}) {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      api(`/api/v1/test-cases/${testCase.id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: detailKey(testSetId) });
      toast.success("Case deleted");
      setOpen(false);
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm" className="text-destructive">
          Delete
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Delete case?</DialogTitle>
          <DialogDescription>
            This removes case #{testCase.position} from the test set. A case
            that already has run results can’t be deleted.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button
            variant="destructive"
            onClick={() => mutation.mutate()}
            disabled={mutation.isPending}
          >
            {mutation.isPending ? "Deleting…" : "Delete"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// --- CSV upload ---

function UploadCsvDialog({ testSetId }: { testSetId: string }) {
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: async (f: File) => {
      const fd = new FormData();
      fd.append("file", f);
      return api<CSVUploadResult>(`/api/v1/test-sets/${testSetId}/cases/bulk`, {
        method: "POST",
        body: fd,
      });
    },
    onSuccess: (result) => {
      if (result.errors.length > 0) {
        toast.error(
          `Rejected: ${result.errors.length} row error(s). Fix the file and retry.`,
        );
      } else {
        toast.success(`Added ${result.created} case(s)`);
        queryClient.invalidateQueries({ queryKey: detailKey(testSetId) });
        setOpen(false);
        setFile(null);
      }
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) setFile(null);
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline">Upload CSV</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Upload CSV</DialogTitle>
          <DialogDescription>
            Header row required: <code>input,category,expected_behavior</code>{" "}
            (any order). Empty <code>category</code> allowed; empty{" "}
            <code>input</code> or <code>expected_behavior</code> rejects the
            whole upload — fix the file and retry.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <Input
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          {mutation.data && mutation.data.errors.length > 0 && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm">
              <p className="mb-2 font-medium text-destructive">
                Row errors ({mutation.data.errors.length}):
              </p>
              <ul className="list-disc space-y-1 pl-5">
                {mutation.data.errors.map((err) => (
                  <li key={err.row}>
                    Row {err.row}: {err.message}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        <DialogFooter>
          <Button
            onClick={() => file && mutation.mutate(file)}
            disabled={!file || mutation.isPending}
          >
            {mutation.isPending ? "Uploading…" : "Upload"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatSigned } from "@/lib/format";
import type { DriftCheck, DriftReport, DriftRow } from "@/lib/types";

const LABEL: Record<DriftCheck, string> = {
  chars: "Length (characters)",
  words: "Length (words)",
  tokens: "Output tokens",
  has_table: "Has a table",
  has_heading: "Has a heading",
  has_list: "Has a list",
  has_code_block: "Has a code block",
  json_valid: "Valid JSON",
  schema_valid: "Matches the schema",
  refusal: "Refuses",
  tool_call: "Writes a tool call",
  cut_off: "Cut off at the token limit",
  tool_call_changed: "Calls a different tool than A",
};

/** "Valid JSON" -> "valid JSON": only the first letter, to keep acronyms. */
const lowerFirst = (text: string) =>
  text.charAt(0).toLowerCase() + text.slice(1);

/** A true minus sign, so negative bounds line up with the signed difference. */
const bound = (v: number) =>
  v < 0 ? `−${Math.abs(v).toFixed(0)}` : v.toFixed(0);

function value(row: DriftRow, v: number): string {
  return row.kind === "rate"
    ? `${v.toFixed(1)}%`
    : Math.round(v).toLocaleString();
}

/** A yes/no check that never happened in either run: nothing to compare. */
const quiet = (row: DriftRow) =>
  row.kind === "rate" && row.baseline === 0 && row.candidate === 0;

function difference(row: DriftRow): string {
  return row.kind === "rate"
    ? `${formatSigned(row.difference, 1)} pts`
    : formatSigned(row.difference, 0);
}

/**
 * How the two runs' outputs differ in length, format, refusals and tool
 * calls, measured on the text itself with no judge (drift.py). A on the left
 * is the baseline.
 */
export function DriftTable({ aId, bId }: { aId: string; bId: string }) {
  const { data, error, isLoading } = useQuery({
    queryKey: ["drift", aId, bId],
    queryFn: () =>
      api<DriftReport>(
        `/api/v1/runs/drift?a=${encodeURIComponent(aId)}&b=${encodeURIComponent(bId)}`,
      ),
  });

  return (
    <section
      className="rounded-lg border border-border bg-card p-6 space-y-4 fade-up"
      aria-labelledby="drift-title"
    >
      <div className="space-y-1">
        <h2 id="drift-title" className="eyebrow">
          Behaviour drift
        </h2>
        <p className="text-sm text-muted-foreground max-w-2xl">
          Measured on the outputs themselves, with no judge: how long they are,
          how they are formatted, whether they refuse.
          {data &&
            ` ${data.paired_cases} case${data.paired_cases === 1 ? "" : "s"} have an output in both runs.`}
        </p>
      </div>

      {isLoading ? (
        <p className="text-sm text-muted-foreground">Measuring…</p>
      ) : error ? (
        <p className="text-sm text-destructive">{error.message}</p>
      ) : data && data.rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No case has an output in both runs, so there is nothing to compare.
        </p>
      ) : data ? (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Check</TableHead>
                <TableHead className="text-right">A</TableHead>
                <TableHead className="text-right">B</TableHead>
                <TableHead className="text-right">
                  B − A{" "}
                  <span className="font-normal text-muted-foreground">
                    [{Math.round(data.level * 100)}% interval]
                  </span>
                </TableHead>
                <TableHead>
                  <span className="sr-only">Changed</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows
                .filter((row) => !quiet(row))
                .map((row) => (
                  <TableRow key={row.check}>
                    <TableCell>
                      <span>{LABEL[row.check]}</span>
                      {(row.n !== data.paired_cases ||
                        row.case_ids_changed.length > 0) && (
                        <span className="block text-xs text-muted-foreground">
                          {row.case_ids_changed.length > 0 &&
                            `${row.case_ids_changed.length} case${row.case_ids_changed.length === 1 ? "" : "s"} differ`}
                          {row.case_ids_changed.length > 0 &&
                            row.n !== data.paired_cases &&
                            ", "}
                          {row.n !== data.paired_cases && `over ${row.n}`}
                        </span>
                      )}
                    </TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {value(row, row.baseline)}
                    </TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {value(row, row.candidate)}
                    </TableCell>
                    <TableCell className="text-right font-mono tabular-nums whitespace-nowrap">
                      {difference(row)}{" "}
                      <span className="text-muted-foreground">
                        {row.ci_low !== null && row.ci_high !== null
                          ? `[${bound(row.ci_low)}, ${bound(row.ci_high)}]`
                          : "[too few]"}
                      </span>
                    </TableCell>
                    <TableCell>
                      {row.flagged && <Badge variant="outline">changed</Badge>}
                    </TableCell>
                  </TableRow>
                ))}
            </TableBody>
          </Table>
          <div className="space-y-1 text-xs text-muted-foreground max-w-3xl">
            {data.rows.some(quiet) && (
              <p>
                Never seen in either run:{" "}
                {data.rows
                  .filter(quiet)
                  .map((row) => lowerFirst(LABEL[row.check]))
                  .join(", ")}
                .
              </p>
            )}
            <p>
              Marked changed when the interval leaves out zero and the
              difference is at least 5 points, or a fifth of A&apos;s length.
              With this many checks, about one report in two marks something by
              chance even when nothing changed. Drift never changes a
              swap&apos;s verdict.
            </p>
            {data.rows.some((r) => r.check === "tokens") && (
              <p>
                Token counts include hidden reasoning tokens, so they are not
                comparable across models. Characters and words are.
              </p>
            )}
            {!data.rows.some((r) => r.check === "tokens") && (
              <p>
                Tokens and cut-off are left out: at least one run did not record
                token counts (re-judged and imported runs do not).
              </p>
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}

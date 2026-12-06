"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, X } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { toast } from "sonner";

import {
  CaseCompareDialog,
  type CasePair,
} from "@/components/case-compare-dialog";
import { SegmentedControl } from "@/components/segmented-control";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import type {
  CaseResult,
  FailureCluster,
  RunCompare,
  Swap,
  SwapFlipCase,
  SwapSlice,
} from "@/lib/types";
import { useAccess } from "@/lib/use-access";
import { cn } from "@/lib/utils";

type Direction = SwapFlipCase["outcome"];

/**
 * A slice's key in state and lists: its name, or "" for the cases with no
 * category. The server never names a slice "": blank categories have none.
 */
const NONE = "";
const keyOf = (name: string | null | undefined) => name ?? NONE;
const nameOf = (key: string) => (key === NONE ? null : key);

function SliceName({ name }: { name: string | null }) {
  return name === null ? (
    <span className="italic text-muted-foreground">No category</span>
  ) : (
    <>{name}</>
  );
}

/** A true minus sign, so negative bounds line up with the signed difference. */
const bound = (v: number) =>
  v < 0 ? `−${Math.abs(v).toFixed(1)}` : v.toFixed(1);

/**
 * Where a swap changed: its paired cases split by category, then the cases
 * that flipped, by category. The split comes from the stored result
 * (slices.py); the outputs and themes are read live from the two runs.
 */
export function WhereItChanged({ swap }: { swap: Swap }) {
  const r = swap.result;
  const [direction, setDirection] = useState<Direction>("to_fail");
  const [selected, setSelected] = useState<string | null>(null);
  const [open, setOpen] = useState<
    (CasePair & { input: string | null }) | null
  >(null);
  const returnFocus = useRef<HTMLElement | null>(null);

  // Both runs' outputs for the side-by-side dialog, and the candidate's
  // failure themes. The same query, and cache, as the Compare page.
  const a = swap.baseline_run_id;
  const b = swap.candidate_run_id;
  const compareKey = ["compare", a, b];
  const compare = useQuery({
    queryKey: compareKey,
    queryFn: () => api<RunCompare>(`/api/v1/runs/compare?a=${a}&b=${b}`),
    retry: false,
  });
  const aBy = new Map(
    compare.data?.run_a.case_results.map((c) => [c.test_case_id, c]) ?? [],
  );
  const bBy = new Map(
    compare.data?.run_b.case_results.map((c) => [c.test_case_id, c]) ?? [],
  );
  const clusters = compare.data?.run_b.failure_clusters ?? null;
  const themeOf = new Map(
    (clusters ?? []).flatMap((c) => c.case_result_ids.map((id) => [id, c])),
  );

  // A swap made before slices existed has none: its cases form one group.
  const slices = r.slices ?? null;
  const order = slices ? slices.map((s) => keyOf(s.name)) : [NONE];
  const chosen = slices?.find((s) => keyOf(s.name) === selected);
  const counts = chosen ?? r.flips;

  /** Show one category, or all again. Opens on a direction it has cases in. */
  function select(slice: SwapSlice) {
    const key = keyOf(slice.name);
    if (key === selected) return setSelected(null);
    setSelected(key);
    if (slice[direction] === 0) {
      setDirection(direction === "to_fail" ? "to_pass" : "to_fail");
    }
  }

  /** One direction's flipped cases, by category in the table's order. */
  function groupsFor(dir: Direction): FlipGroup[] {
    const shown = swap.flip_cases.filter(
      (c) =>
        c.outcome === dir && (selected === null || keyOf(c.slice) === selected),
    );
    return order
      .map((key) => ({
        key,
        name: nameOf(key),
        cases: shown.filter((c) => !slices || keyOf(c.slice) === key),
      }))
      .filter((g) => g.cases.length > 0);
  }

  function openCase(c: SwapFlipCase, target: HTMLElement) {
    const pa = aBy.get(c.case_id);
    const pb = bBy.get(c.case_id);
    if (!pa || !pb) return;
    returnFocus.current = target;
    setOpen({ a: pa, b: pb, input: c.input });
  }

  return (
    <section
      className="rounded-lg border border-border bg-card p-6 space-y-5 fade-up"
      aria-labelledby="where-title"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="where-title" className="eyebrow">
          Where it changed
        </h2>
        <Button asChild variant="ghost" size="sm" className="print:hidden">
          <Link href={`/compare?a=${a}&b=${b}`}>
            Open case by case in Compare
          </Link>
        </Button>
      </div>

      {slices && (
        <SliceTable
          slices={slices}
          level={r.ci_level}
          selected={selected}
          onSelect={select}
        />
      )}

      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3 print:hidden">
          <SegmentedControl<Direction>
            label="Which cases"
            value={direction}
            onChange={setDirection}
            options={[
              {
                value: "to_fail",
                label: `Passed → failed · ${counts.to_fail}`,
              },
              {
                value: "to_pass",
                label: `Failed → passed · ${counts.to_pass}`,
              },
            ]}
          />
          {selected !== null && (
            <Button variant="ghost" size="sm" onClick={() => setSelected(null)}>
              <X aria-hidden className="h-3.5 w-3.5" />
              Show every category
            </Button>
          )}
        </div>
        <p className="text-xs text-muted-foreground print:hidden">
          Click a case to read both answers side by side.
        </p>

        {(["to_fail", "to_pass"] as const).map((dir) => (
          // Both directions print; on screen only the chosen one shows.
          <div
            key={dir}
            className={cn(
              "space-y-4",
              dir !== direction && "hidden print:block",
            )}
          >
            <p className="hidden print:block text-sm font-medium">
              {dir === "to_fail"
                ? "Passed before, failed now"
                : "Failed before, passed now"}
            </p>
            <FlipGroups
              groups={groupsFor(dir)}
              split={!!slices}
              empty={`No case went from ${dir === "to_fail" ? "pass to fail" : "fail to pass"}${selected !== null ? " in this category" : ""}.`}
              row={(c) => (
                <FlipRow
                  key={c.case_id}
                  flip={c}
                  theme={themeFor(c, bBy, themeOf)}
                  canOpen={aBy.has(c.case_id) && bBy.has(c.case_id)}
                  onOpen={openCase}
                />
              )}
            />
          </div>
        ))}

        {direction === "to_fail" && r.flips.to_fail > 0 && (
          <Themes
            runId={b}
            clusters={clusters}
            loaded={!!compare.data}
            compareKey={compareKey}
          />
        )}
      </div>

      <CaseCompareDialog
        open={open}
        onClose={() => setOpen(null)}
        labels={["Baseline", "Candidate"]}
        input={open?.input}
        returnFocus={returnFocus}
      />
    </section>
  );
}

type FlipGroup = { key: string; name: string | null; cases: SwapFlipCase[] };

function FlipGroups({
  groups,
  split,
  empty,
  row,
}: {
  groups: FlipGroup[];
  /** Whether the cases are split by category (not on swaps made before). */
  split: boolean;
  empty: string;
  row: (c: SwapFlipCase) => React.ReactNode;
}) {
  if (groups.length === 0) {
    return <p className="text-sm text-muted-foreground">{empty}</p>;
  }
  return (
    <>
      {groups.map((g) => (
        <div key={g.key} className="space-y-1.5">
          {split && (
            <p className="text-sm font-medium">
              <SliceName name={g.name} />{" "}
              <span className="font-mono tabular-nums text-muted-foreground">
                {g.cases.length}
              </span>
            </p>
          )}
          <ol className="divide-y divide-border rounded-md border border-border">
            {g.cases.map(row)}
          </ol>
        </div>
      ))}
    </>
  );
}

function themeFor(
  c: SwapFlipCase,
  bBy: Map<string, CaseResult>,
  themeOf: Map<string, FailureCluster>,
): FailureCluster | undefined {
  if (c.outcome !== "to_fail") return undefined;
  const cand = bBy.get(c.case_id);
  return cand ? themeOf.get(cand.id) : undefined;
}

function SliceTable({
  slices,
  level,
  selected,
  onSelect,
}: {
  slices: SwapSlice[];
  level: number;
  selected: string | null;
  onSelect: (slice: SwapSlice) => void;
}) {
  if (slices.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No case was scored in both runs, so there is nothing to split.
      </p>
    );
  }
  if (slices.length === 1) {
    return (
      <p className="text-sm text-muted-foreground">
        {slices[0].name === null
          ? "No case has a category, so the cases can't be split by one."
          : `Every compared case is in one category, ${slices[0].name}, so the split is the swap itself.`}
      </p>
    );
  }
  return (
    <div className="space-y-2">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Category</TableHead>
            <TableHead className="text-right">Cases</TableHead>
            <TableHead className="text-right">Passed → failed</TableHead>
            <TableHead className="text-right">Failed → passed</TableHead>
            <TableHead className="text-right">
              Difference{" "}
              <span className="font-normal text-muted-foreground">
                [{Math.round(level * 100)}% interval]
              </span>
            </TableHead>
            <TableHead>
              <span className="sr-only">Note</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {slices.map((s) => {
            const key = keyOf(s.name);
            const flips = s.to_fail + s.to_pass;
            const active = selected === key;
            return (
              <TableRow key={key} className={cn(active && "bg-secondary/60")}>
                <TableCell>
                  {flips > 0 ? (
                    <button
                      type="button"
                      aria-pressed={active}
                      onClick={() => onSelect(s)}
                      className="lime-underline text-left rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      title="Show only this category's cases"
                    >
                      <SliceName name={s.name} />
                    </button>
                  ) : (
                    <SliceName name={s.name} />
                  )}
                </TableCell>
                <Num>{s.paired_cases}</Num>
                <Num>{s.to_fail}</Num>
                <Num>{s.to_pass}</Num>
                <TableCell className="text-right font-mono tabular-nums whitespace-nowrap">
                  {formatSigned(s.difference_pp)} pts
                  {s.ci_low_pp !== null && s.ci_high_pp !== null && (
                    <span className="text-muted-foreground">
                      {" "}
                      [{bound(s.ci_low_pp)}, {bound(s.ci_high_pp)}]
                    </span>
                  )}
                </TableCell>
                <TableCell>
                  {s.too_small && (
                    <Badge variant="outline" className="whitespace-nowrap">
                      Too few cases to judge
                    </Badge>
                  )}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      <p className="max-w-3xl text-xs text-muted-foreground">
        A category under 10 cases gets no interval: one case there moves its
        pass rate by more than 10 points. Each interval is worked out on its
        own, so with several categories one can leave out zero by chance. Only
        the swap as a whole has a verdict.
      </p>
    </div>
  );
}

function Num({ children }: { children: React.ReactNode }) {
  return (
    <TableCell className="text-right font-mono tabular-nums">
      {children}
    </TableCell>
  );
}

function FlipRow({
  flip: c,
  theme,
  canOpen,
  onOpen,
}: {
  flip: SwapFlipCase;
  theme: FailureCluster | undefined;
  canOpen: boolean;
  onOpen: (c: SwapFlipCase, target: HTMLElement) => void;
}) {
  const text = c.input ?? "This case's text is not in the frozen copy.";
  return (
    <li className="flex gap-4 p-3 break-inside-avoid">
      <span className="w-10 shrink-0 pt-0.5 font-mono text-xs tabular-nums text-muted-foreground">
        #{c.position ?? "?"}
      </span>
      <div className="min-w-0 flex-1 space-y-1.5">
        {canOpen ? (
          // The mouse way in; the View button is the keyboard one, so this
          // stays out of the tab order to give each case one stop.
          <button
            type="button"
            tabIndex={-1}
            onClick={(e) => onOpen(c, e.currentTarget)}
            className="block w-full text-left rounded-sm hover:text-foreground/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            title="Open both outputs side by side"
          >
            <span className="line-clamp-3 whitespace-pre-wrap break-words text-sm print:line-clamp-none">
              {text}
            </span>
          </button>
        ) : (
          <p className="line-clamp-3 whitespace-pre-wrap break-words text-sm print:line-clamp-none">
            {text}
          </p>
        )}
        {theme && (
          <Badge
            variant="secondary"
            className="px-1.5 py-0 text-[10px]"
            title={theme.summary}
          >
            {theme.theme}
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
      {canOpen && (
        <Button
          variant="outline"
          size="sm"
          className="shrink-0 print:hidden"
          aria-label={`View case ${c.position ?? ""}`.trim()}
          onClick={(e) => onOpen(c, e.currentTarget)}
        >
          <Eye aria-hidden className="h-3.5 w-3.5" />
          View
        </Button>
      )}
    </li>
  );
}

/**
 * The candidate's failure themes (clustering.py), read live: a model-written
 * reading aid, not part of the report. One model call, cached on the run.
 */
function Themes({
  runId,
  clusters,
  loaded,
  compareKey,
}: {
  runId: string;
  clusters: FailureCluster[] | null;
  loaded: boolean;
  compareKey: string[];
}) {
  const { readOnly } = useAccess();
  const queryClient = useQueryClient();
  const group = useMutation({
    mutationFn: () =>
      api<FailureCluster[]>(`/api/v1/runs/${runId}/cluster-failures`, {
        method: "POST",
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: compareKey });
      queryClient.invalidateQueries({ queryKey: ["runs", runId] });
    },
    onError: (e) => toast.error(e.message),
  });

  if (!loaded) return null;
  if (clusters !== null) {
    return clusters.length > 0 ? (
      <p className="text-xs text-muted-foreground print:hidden">
        Tags are the candidate run&apos;s failure themes, written by a model.
        They help reading; they are not part of the report.
      </p>
    ) : null;
  }
  if (readOnly) return null;
  return (
    <div className="flex flex-wrap items-center gap-3 print:hidden">
      <Button
        variant="secondary"
        size="sm"
        onClick={() => group.mutate()}
        loading={group.isPending}
      >
        Group failures into themes
      </Button>
      <span className="text-xs text-muted-foreground">
        One model call on the candidate run, kept for next time.
      </span>
    </div>
  );
}

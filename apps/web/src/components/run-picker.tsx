"use client";

import { PassRate } from "@/components/pass-rate";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { formatShortDateTime } from "@/lib/format";
import { modelName } from "@/lib/models";
import type { RunListItem } from "@/lib/types";
import { cn } from "@/lib/utils";

/** One row of the list: a run, and whether it hangs under its source run. */
export type RunOption = { run: RunListItem; nested: boolean };

export type RunGroup = {
  key: string;
  label: string;
  /** What picking from this group means, shown under the label. */
  hint?: string;
  /** Shown at the right of the label, e.g. "6 runs". */
  aside?: string;
  options: RunOption[];
};

/**
 * Scratch data made by verification scripts rather than by a person: test sets
 * and agents named "__…" or "… (safe to delete)".
 */
const SCRATCH_NAME = /^__|\(safe to delete\)/i;

/**
 * Whether a run belongs in the picker. Scratch runs and runs with nothing
 * scored (every case errored, e.g. under a retired model) have nothing to
 * compare, so they stay out of the lists; they are still in the database.
 */
export function isPickable(run: RunListItem): boolean {
  return (
    run.pass_rate !== null &&
    !SCRATCH_NAME.test(run.test_set_name) &&
    !SCRATCH_NAME.test(run.agent_name)
  );
}

const byStartAsc = (x: RunListItem, y: RunListItem) =>
  x.started_at.localeCompare(y.started_at);
const byStartDesc = (x: RunListItem, y: RunListItem) =>
  y.started_at.localeCompare(x.started_at);

/**
 * Run A's list: one group per test set, newest activity first. Inside a group
 * each original run is followed by its re-judges, which share its outputs and
 * differ only in the judge, so they read as one family.
 */
export function groupByTestSet(runs: RunListItem[]): RunGroup[] {
  const ids = new Set(runs.map((r) => r.id));
  const sets = new Map<string, RunListItem[]>();
  for (const r of runs) {
    const list = sets.get(r.test_set_id) ?? [];
    list.push(r);
    sets.set(r.test_set_id, list);
  }
  const latest = (list: RunListItem[]) =>
    list.reduce((max, r) => (r.started_at > max ? r.started_at : max), "");
  const isChild = (r: RunListItem) =>
    r.source_run_id !== null && ids.has(r.source_run_id);
  return [...sets.values()]
    .sort((x, y) => latest(y).localeCompare(latest(x)))
    .map((list) => {
      // A re-judge whose source isn't listed (deleted, or not completed) stands
      // on its own rather than vanishing.
      const options: RunOption[] = [];
      for (const parent of list.filter((r) => !isChild(r)).sort(byStartDesc)) {
        options.push({ run: parent, nested: false });
        for (const child of list
          .filter((r) => r.source_run_id === parent.id)
          .sort(byStartAsc)) {
          options.push({ run: child, nested: true });
        }
      }
      return {
        key: list[0].test_set_id,
        label: list[0].test_set_name,
        aside: `${list.length} ${list.length === 1 ? "run" : "runs"}`,
        options,
      };
    });
}

/**
 * Run B's list, grouped by what the comparison with A isolates. A clean
 * comparison changes one thing: the outputs (same judge) or the judging (same
 * outputs, i.e. a re-judge of the same run). Changing both is still allowed,
 * but the label says so before the numbers do.
 */
export function groupByRelation(
  runs: RunListItem[],
  a: RunListItem,
): RunGroup[] {
  const family = (r: RunListItem) => r.source_run_id ?? r.id;
  const sameJudge: RunListItem[] = [];
  const sameOutputs: RunListItem[] = [];
  const both: RunListItem[] = [];
  for (const r of runs) {
    if (r.id === a.id || r.test_set_id !== a.test_set_id) continue;
    if (family(r) === family(a)) sameOutputs.push(r);
    else if (r.judge_model === a.judge_model) sameJudge.push(r);
    else both.push(r);
  }
  const group = (
    key: string,
    label: string,
    hint: string,
    list: RunListItem[],
  ): RunGroup => ({
    key,
    label,
    hint,
    // Original runs before re-judges: original against original is the
    // usual A/B, so it shouldn't sit under a newer re-judge.
    options: list
      .sort(
        (x, y) =>
          Number(x.source_run_id !== null) - Number(y.source_run_id !== null) ||
          byStartDesc(x, y),
      )
      .map((run) => ({ run, nested: false })),
  });
  return [
    group(
      "judge",
      "Same judge as run A",
      "Any difference comes from the outputs.",
      sameJudge,
    ),
    group(
      "outputs",
      "Same outputs as run A",
      "Any difference comes from the judging.",
      sameOutputs,
    ),
    group(
      "both",
      "Different outputs and judge",
      "Two things change, so a difference can't be pinned on either.",
      both,
    ),
  ].filter((g) => g.options.length > 0);
}

/** "Judged by gpt-oss-120b", or for a re-judge "Re-judged by …", "… again". */
export function judgePhrase(
  run: RunListItem,
  source: RunListItem | undefined,
): string {
  const judge = modelName(run.judge_model);
  if (!run.source_run_id) return `Judged by ${judge}`;
  const again = source?.judge_model === run.judge_model ? " again" : "";
  return `Re-judged by ${judge}${again}`;
}

function AgentName({
  run,
  wrap = false,
}: {
  run: RunListItem;
  /** Wrap to two lines instead of cutting the name short. */
  wrap?: boolean;
}) {
  return (
    <span
      className={cn(
        "block font-medium",
        wrap ? "line-clamp-2 break-words" : "truncate",
      )}
    >
      {run.agent_name}
      {run.agent_version != null && (
        <span className="ml-1.5 text-xs font-normal text-muted-foreground">
          v{run.agent_version}
        </span>
      )}
    </span>
  );
}

/** The chosen run inside the trigger: agent, then who judged it and when. */
function RunSummary({
  run,
  source,
}: {
  run: RunListItem;
  source: RunListItem | undefined;
}) {
  return (
    <span className="flex w-full min-w-0 items-center gap-3 text-left">
      <span className="min-w-0 flex-1">
        {/* The variant is at the end of the name and is what tells runs
            apart, so the name wraps rather than losing it; on a phone the
            date gives way instead (the list still shows it). */}
        <AgentName run={run} wrap />
        <span className="block truncate text-xs text-muted-foreground">
          {judgePhrase(run, source)}
          <span className="hidden sm:inline">
            {" "}
            on {formatShortDateTime(run.started_at)}
          </span>
        </span>
      </span>
      <PassRate
        rate={run.pass_rate}
        className="shrink-0 text-sm text-muted-foreground"
      />
    </span>
  );
}

export function RunPicker({
  id,
  groups,
  runs,
  value,
  onValueChange,
  placeholder,
  disabled,
}: {
  id: string;
  groups: RunGroup[];
  /** Every listed run, to look up a re-judge's source. */
  runs: RunListItem[];
  value: RunListItem | undefined;
  onValueChange: (id: string) => void;
  placeholder: string;
  disabled?: boolean;
}) {
  const byId = new Map(runs.map((r) => [r.id, r]));
  const sourceOf = (r: RunListItem) =>
    r.source_run_id ? byId.get(r.source_run_id) : undefined;

  return (
    <Select
      // "" shows the placeholder; undefined would make the select uncontrolled.
      value={value?.id ?? ""}
      onValueChange={onValueChange}
      disabled={disabled}
    >
      <SelectTrigger
        id={id}
        className="min-h-13 w-full min-w-0 text-left whitespace-normal data-[size=default]:h-auto *:data-[slot=select-value]:line-clamp-none *:data-[slot=select-value]:min-w-0 *:data-[slot=select-value]:flex-1"
      >
        <SelectValue placeholder={placeholder}>
          {value && <RunSummary run={value} source={sourceOf(value)} />}
        </SelectValue>
      </SelectTrigger>
      <SelectContent
        position="popper"
        className="max-h-[min(30rem,var(--radix-select-content-available-height))] w-(--radix-select-trigger-width)"
      >
        {groups.map((group) => (
          <SelectGroup key={group.key} className="p-0 pb-1">
            {/* Sticky, so a long group keeps its name in view while scrolling. */}
            <SelectLabel className="sticky top-0 z-10 border-b border-border bg-popover px-3 pt-2.5 pb-2">
              <span className="flex items-baseline justify-between gap-3">
                <span className="truncate text-sm font-medium text-foreground">
                  {group.label}
                </span>
                {group.aside && (
                  <span className="shrink-0 tabular-nums">
                    {/* Screen readers run label and count together without it. */}
                    <span className="sr-only">, </span>
                    {group.aside}
                  </span>
                )}
              </span>
              {group.hint && (
                <span className="block">
                  <span className="sr-only">. </span>
                  {group.hint}
                </span>
              )}
            </SelectLabel>
            <div className="px-1 pt-1">
              {/* Rows wrap on a phone rather than cutting off the variant at
                  the end of an agent's name, the part that tells runs apart. */}
              {group.options.map(({ run, nested }) => (
                <SelectItem
                  key={run.id}
                  value={run.id}
                  textValue={`${run.agent_name} ${judgePhrase(run, sourceOf(run))}`}
                  className={cn(
                    "py-1.5 pl-2 *:[span]:last:w-full *:[span]:last:min-w-0 *:[span]:last:gap-3",
                    // A quiet highlight: a solid accent bar is too loud on
                    // rows this dense, and the list opens with one row lit.
                    "focus:bg-foreground/8 focus:text-foreground not-data-[variant=destructive]:focus:**:text-foreground",
                    // A re-judge hangs off its source run on a thin rule.
                    nested &&
                      "pl-7 before:absolute before:inset-y-0 before:left-3.5 before:w-px before:bg-foreground/20",
                  )}
                >
                  {nested ? (
                    <span className="min-w-0 flex-1 text-muted-foreground sm:truncate">
                      {judgePhrase(run, sourceOf(run))}
                      <span className="ml-2 hidden text-xs sm:inline">
                        {formatShortDateTime(run.started_at)}
                      </span>
                    </span>
                  ) : (
                    <span className="min-w-0 flex-1">
                      <AgentName run={run} wrap />
                      <span className="block text-xs text-muted-foreground sm:truncate">
                        {judgePhrase(run, sourceOf(run))} on{" "}
                        {formatShortDateTime(run.started_at)}
                      </span>
                    </span>
                  )}
                  <PassRate
                    rate={run.pass_rate}
                    className="shrink-0 text-xs text-muted-foreground"
                  />
                </SelectItem>
              ))}
            </div>
          </SelectGroup>
        ))}
      </SelectContent>
    </Select>
  );
}

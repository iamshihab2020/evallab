import { Badge } from "@/components/ui/badge";
import { modelName } from "@/lib/models";
import type { RunOrigin, RunStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

type LabelledRun = {
  test_set_name: string;
  agent_name: string;
  agent_version: number | null;
  judge_model: string;
  source_run_id?: string | null;
  origin?: RunOrigin;
};

/**
 * One run in words. Test set and agent alone are ambiguous once an agent has
 * several versions or a run has been re-judged, so the version and the judge
 * are part of the name.
 */
export function runLabel(
  run: LabelledRun,
  {
    testSet = true,
    judge = true,
    judgeFirst = false,
  }: {
    testSet?: boolean;
    judge?: boolean;
    /**
     * Put the judge (and the re-judge marker) first. Use it where the end of
     * the label can be truncated: the judge is what tells a baseline from its
     * re-judges, so it must not be the part that gets cut.
     */
    judgeFirst?: boolean;
  } = {},
): string {
  const agent =
    run.agent_version != null
      ? `${run.agent_name} v${run.agent_version}`
      : run.agent_name;
  const judgeText = judgeFirst
    ? run.source_run_id
      ? `re-judge by ${modelName(run.judge_model)}`
      : `${modelName(run.judge_model)} judge`
    : `${modelName(run.judge_model)} judge${run.source_run_id ? " (re-judge)" : ""}`;
  const parts = judgeFirst
    ? [judge ? judgeText : null, testSet ? run.test_set_name : null, agent]
    : [testSet ? run.test_set_name : null, agent, judge ? judgeText : null];
  return parts.filter(Boolean).join(" · ");
}

/** The same label with the agent in front and the details muted. */
export function RunLabel({
  run,
  testSet = true,
  judge = true,
  className,
}: {
  run: LabelledRun;
  testSet?: boolean;
  judge?: boolean;
  className?: string;
}) {
  return (
    // Wraps rather than hiding parts: on a phone the judge drops to its own
    // line, so a baseline and its re-judges never look identical.
    <span
      className={cn(
        "inline-flex min-w-0 max-w-full flex-wrap items-baseline gap-x-2 gap-y-0.5",
        className,
      )}
    >
      {testSet && (
        <span className="max-w-full truncate font-medium">
          {run.test_set_name}
        </span>
      )}
      <span className="max-w-full truncate text-muted-foreground">
        {run.agent_name}
        {run.agent_version != null && run.origin !== "imported" && (
          <span className="ml-1.5 font-mono text-xs">v{run.agent_version}</span>
        )}
        {run.origin === "imported" && (
          <Badge
            variant="outline"
            className="ml-1.5 px-1.5 py-0 text-[10px]"
            title="Outputs imported from a file; only the judge ran here."
          >
            imported
          </Badge>
        )}
      </span>
      {judge && (
        <span className="inline-flex shrink-0 items-baseline gap-1.5 font-mono text-xs text-muted-foreground">
          {modelName(run.judge_model)}
          {run.source_run_id && (
            <Badge variant="outline" className="px-1.5 py-0 text-[10px]">
              re-judge
            </Badge>
          )}
        </span>
      )}
    </span>
  );
}

const STATUS_VARIANT: Record<RunStatus, "pass" | "destructive" | "pending"> = {
  completed: "pass",
  failed: "destructive",
  running: "pending",
  pending: "pending",
};

/** A run's status as a badge; running and pending pulse unless motion is reduced. */
export function RunStatusBadge({ status }: { status: RunStatus }) {
  return <Badge variant={STATUS_VARIANT[status]}>{status}</Badge>;
}

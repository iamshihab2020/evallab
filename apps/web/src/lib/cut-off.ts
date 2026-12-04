import type { CaseResult } from "@/lib/types";

/**
 * True when a reply used its whole max_tokens budget: the model stopped
 * because it ran out of tokens, not because it had finished, so the text is
 * cut off and the judge scored the cut-off version. Unknown counts (null) never
 * count as cut off; re-judges store no agent token counts, for example.
 */
export function isCutOff(
  cr: Pick<CaseResult, "agent_output_tokens">,
  maxTokens: number | null | undefined,
): boolean {
  return (
    cr.agent_output_tokens != null &&
    maxTokens != null &&
    cr.agent_output_tokens >= maxTokens
  );
}

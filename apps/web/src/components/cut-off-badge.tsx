import { Badge } from "@/components/ui/badge";

/** Marks a reply that hit the token limit, so nobody scores it as if it were whole. */
export function CutOffBadge({
  maxTokens,
  compact = false,
}: {
  maxTokens: number;
  compact?: boolean;
}) {
  return (
    <Badge
      variant="outline"
      title={`The reply used all ${maxTokens} tokens it was allowed and stopped mid-generation. The judge scored the cut-off text.`}
    >
      {compact ? "cut off" : `Cut off at the ${maxTokens}-token limit`}
    </Badge>
  );
}

import { Button } from "@/components/ui/button";
import { isNotFound } from "@/lib/api";

/**
 * A failed load. Only a real 404 reads as "not found"; anything else (a
 * timeout, a 500, an API still waking up) gets the message and a retry.
 */
export function QueryError({
  error,
  what,
  onRetry,
}: {
  error: Error;
  /** What failed to load, as a noun: "run", "study". */
  what: string;
  onRetry: () => void;
}) {
  if (isNotFound(error)) {
    return (
      <p className="text-sm text-destructive">
        No {what} with this id was found.
      </p>
    );
  }
  return (
    <div
      role="alert"
      className="space-y-3 rounded-lg border border-destructive/40 bg-destructive/[0.06] p-4"
    >
      <p className="text-sm text-destructive">
        Couldn&apos;t load the {what}: {error.message}
      </p>
      <Button type="button" size="sm" variant="outline" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

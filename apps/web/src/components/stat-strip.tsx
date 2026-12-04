import { CountingNumber } from "@animate-ui/react/primitives/texts/counting-number";
import type { ReactNode } from "react";

/**
 * The headline figures of an index page. A plain number counts up to its
 * value once (and shows it at once under reduced motion); anything already
 * formatted, like a percentage, is shown as given.
 */
export function StatStrip({
  items,
}: {
  items: { label: string; value: ReactNode }[];
}) {
  return (
    <dl className="mb-6 flex flex-wrap items-baseline gap-x-10 gap-y-2">
      {items.map((s, i) => (
        // The label comes first in the markup (a term, then its value) and is
        // shown after the figure.
        <div
          key={i}
          className="flex flex-row-reverse items-baseline justify-end gap-2"
        >
          <dt className="text-sm text-muted-foreground">{s.label}</dt>
          <dd className="font-mono text-2xl tabular-nums tracking-tight">
            {typeof s.value === "number" ? (
              <CountingNumber number={s.value} />
            ) : (
              s.value
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

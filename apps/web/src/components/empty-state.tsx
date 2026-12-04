import type { ReactNode } from "react";

export function EmptyState({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string;
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="fade-up rounded-lg border border-dashed border-border px-8 py-14">
      <div className="mx-auto max-w-md space-y-3 text-center">
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h2 className="font-display text-xl">{title}</h2>
        {description && (
          <p className="text-sm leading-relaxed text-muted-foreground">
            {description}
          </p>
        )}
        {action && <div className="flex justify-center pt-3">{action}</div>}
      </div>
    </div>
  );
}

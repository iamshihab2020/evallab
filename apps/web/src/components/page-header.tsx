import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

export function PageHeader({
  back,
  eyebrow,
  title,
  blurb,
  action,
}: {
  back?: { href: string; label: string };
  eyebrow?: ReactNode;
  title: ReactNode;
  blurb?: ReactNode;
  action?: ReactNode;
}) {
  // The heading is in the first paint, unanimated: it is what a reader needs
  // first. Only the content under it fades in.
  return (
    <header className="mb-8 border-b border-border pb-6">
      {back && (
        <Link
          href={back.href}
          className="group mb-4 inline-flex items-center gap-1.5 rounded-sm text-sm print:hidden text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft
            aria-hidden
            className="h-3.5 w-3.5 transition-[translate] duration-200 motion-safe:group-hover:-translate-x-0.5"
          />
          <span>Back to {back.label}</span>
        </Link>
      )}
      <div className="flex flex-wrap items-end justify-between gap-6">
        <div className="min-w-0 space-y-2">
          {eyebrow && <p className="eyebrow">{eyebrow}</p>}
          <h1 className="font-display text-3xl leading-tight">{title}</h1>
          {blurb && (
            <p className="max-w-xl text-sm leading-relaxed text-muted-foreground">
              {blurb}
            </p>
          )}
        </div>
        {/* Buttons do nothing on paper. */}
        {action && <div className="shrink-0 print:hidden">{action}</div>}
      </div>
    </header>
  );
}

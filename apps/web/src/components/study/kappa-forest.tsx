import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { StudyPairAgreement } from "@/lib/types";

const TICKS = [0, 0.2, 0.4, 0.6, 0.8, 1];
// Landis and Koch call κ above 0.6 "substantial"; drawn as a faint guide only.
const SUBSTANTIAL = 0.6;

/**
 * Each pair's weighted κ as a dot with its 95% interval: a forest plot on a
 * shared 0-1 axis, so overlapping intervals are visible at a glance. Values
 * are printed at the right, so nothing depends on reading the plot.
 */
export function KappaForest({
  agreement,
  label,
}: {
  agreement: StudyPairAgreement[];
  label: Map<string, string>;
}) {
  const rows = agreement.filter((p) => p.weighted_kappa !== null);
  if (rows.length === 0)
    return (
      <p className="text-sm text-muted-foreground">
        No pair of raters has scored the same outputs yet.
      </p>
    );

  // Kappa can go below 0; widen the axis only when the data does.
  const lowest = Math.min(0, ...rows.map((p) => p.ci_low ?? p.weighted_kappa!));
  const min = Math.floor(lowest * 5) / 5;
  const x = (v: number) => `${((v - min) / (1 - min)) * 100}%`;
  const ticks = [...(min < 0 ? [min] : []), ...TICKS];

  return (
    <figure className="space-y-2">
      <div className="grid grid-cols-[minmax(0,7rem)_1fr_auto] items-center gap-x-3 sm:grid-cols-[minmax(0,16rem)_1fr_auto] sm:gap-x-4 gap-y-1.5 text-sm">
        {rows.map((p) => {
          const k = p.weighted_kappa!;
          const name = `${label.get(p.rater_a)} vs ${label.get(p.rater_b)}`;
          const hasCi = p.ci_low !== null && p.ci_high !== null;
          const value = `${k.toFixed(2)}${hasCi ? ` [${p.ci_low!.toFixed(2)}, ${p.ci_high!.toFixed(2)}]` : ""}`;
          return (
            <div key={`${p.rater_a}|${p.rater_b}`} className="contents">
              <span
                className="truncate text-xs text-muted-foreground"
                title={name}
              >
                {name}
              </span>
              <Tooltip>
                <TooltipTrigger asChild>
                  <div
                    tabIndex={0}
                    aria-label={`${name}: kappa ${value}, n = ${p.n}`}
                    className="relative h-7 rounded-sm outline-none ring-ring focus-visible:ring-2"
                  >
                    {/* Recessive grid and the "substantial" guide */}
                    {ticks.map((t) => (
                      <span
                        key={t}
                        aria-hidden
                        className="absolute inset-y-0 w-px bg-border"
                        style={{ left: x(t) }}
                      />
                    ))}
                    <span
                      aria-hidden
                      className="absolute inset-y-0 border-l border-dashed border-muted-foreground/50"
                      style={{ left: x(SUBSTANTIAL) }}
                    />
                    {hasCi && (
                      <span
                        aria-hidden
                        className="absolute top-1/2 h-0.5 -translate-y-1/2 rounded-full bg-accent/70"
                        style={{
                          left: x(p.ci_low!),
                          width: `calc(${x(p.ci_high!)} - ${x(p.ci_low!)})`,
                        }}
                      />
                    )}
                    <span
                      aria-hidden
                      className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent ring-2 ring-card"
                      style={{ left: x(k) }}
                    />
                  </div>
                </TooltipTrigger>
                <TooltipContent>
                  <p className="font-mono tabular-nums">
                    κ {value} · n = {p.n}
                  </p>
                  <p>{name}</p>
                </TooltipContent>
              </Tooltip>
              <span className="font-mono text-xs tabular-nums whitespace-nowrap">
                {/* On a phone the interval drops out here to leave room for
                    the plot; it stays in the plot, the tooltip and the table. */}
                {k.toFixed(2)}
                {hasCi && (
                  <span className="hidden sm:inline">
                    {` [${p.ci_low!.toFixed(2)}, ${p.ci_high!.toFixed(2)}]`}
                  </span>
                )}
              </span>
            </div>
          );
        })}
        {/* Axis labels under the plot column */}
        <span />
        <div className="relative h-4 text-[10px] font-mono text-muted-foreground">
          {ticks.map((t) => (
            <span
              key={t}
              // Narrow screens keep only the ends and the 0.6 guide.
              className={`absolute -translate-x-1/2 ${
                t === min || t === 1 || t === SUBSTANTIAL
                  ? ""
                  : "hidden sm:inline"
              }`}
              style={{ left: x(t) }}
            >
              {t.toFixed(1)}
            </span>
          ))}
        </div>
        <span />
      </div>
      <figcaption className="text-xs text-muted-foreground">
        Weighted κ, dot, with its 95% bootstrap interval. Dashed line: 0.6,
        where agreement is usually called substantial.
      </figcaption>
    </figure>
  );
}

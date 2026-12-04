import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatPct } from "@/lib/format";
import type { StudyPairAgreement, StudyRaterSummary } from "@/lib/types";

// Sequential, one hue: more agreement is more accent. Capped so the text on
// the strongest cell keeps 4.5:1 in dark mode.
const MAX_MIX = 60;

function cellBackground(kappa: number | null): string | undefined {
  if (kappa === null) return undefined;
  const mix = Math.round(Math.max(0, Math.min(1, kappa)) * MAX_MIX);
  return `color-mix(in oklch, var(--accent) ${mix}%, var(--card))`;
}

function describe(p: StudyPairAgreement, a: string, b: string): string {
  if (p.weighted_kappa === null) return `${a} and ${b}: no shared outputs yet`;
  const ci =
    p.ci_low !== null && p.ci_high !== null
      ? `, 95% CI ${p.ci_low.toFixed(2)} to ${p.ci_high.toFixed(2)}`
      : "";
  return `${a} and ${b}: weighted kappa ${p.weighted_kappa.toFixed(2)}${ci}, over ${p.n} outputs`;
}

/**
 * Weighted κ for every pair of raters as a lower-triangle heatmap. The table
 * below it on the study page carries the same numbers, so the colour and the
 * tooltip only add to what is already readable.
 */
export function AgreementMatrix({
  raters,
  agreement,
}: {
  raters: StudyRaterSummary[];
  agreement: StudyPairAgreement[];
}) {
  const pair = (a: string, b: string) =>
    agreement.find(
      (p) =>
        (p.rater_a === a && p.rater_b === b) ||
        (p.rater_a === b && p.rater_b === a),
    );
  const rows = raters.slice(1);
  const cols = raters.slice(0, -1);

  return (
    <div className="space-y-3">
      <div className="overflow-x-auto">
        <table className="border-separate border-spacing-0.5 text-sm">
          <caption className="sr-only">
            Weighted kappa between each pair of raters, with 95% intervals
          </caption>
          <thead>
            <tr>
              <td />
              {cols.map((c) => (
                <th
                  key={c.key}
                  scope="col"
                  className="w-28 px-2 pb-1 text-left align-bottom text-xs font-normal text-muted-foreground"
                >
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.key}>
                <th
                  scope="row"
                  className="pr-3 text-left text-xs font-normal text-muted-foreground whitespace-nowrap"
                >
                  {r.label}
                </th>
                {cols.map((c, j) => {
                  if (j > i) return <td key={c.key} />;
                  const p = pair(r.key, c.key);
                  if (!p) return <td key={c.key} />;
                  const k = p.weighted_kappa;
                  return (
                    <td key={c.key} className="p-0">
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <div
                            tabIndex={0}
                            aria-label={describe(p, r.label, c.label)}
                            className="h-full rounded-md px-2.5 py-2 outline-none ring-ring transition-shadow hover:ring-1 focus-visible:ring-2"
                            style={{ background: cellBackground(k) }}
                          >
                            <div className="font-mono text-base tabular-nums">
                              {k === null ? "—" : k.toFixed(2)}
                            </div>
                            {/* Muted grey drops under 4.5:1 on the
                                stronger fills, so tinted cells use the
                                body ink, slightly softened. */}
                            <div
                              className={`whitespace-nowrap font-mono text-[11px] tabular-nums ${
                                k === null
                                  ? "text-muted-foreground"
                                  : "text-foreground/80"
                              }`}
                            >
                              {p.ci_low !== null && p.ci_high !== null
                                ? `[${p.ci_low.toFixed(2)}, ${p.ci_high.toFixed(2)}]`
                                : `n = ${p.n}`}
                            </div>
                          </div>
                        </TooltipTrigger>
                        <TooltipContent className="space-y-0.5">
                          <p className="font-mono tabular-nums">
                            κ {k === null ? "—" : k.toFixed(2)} · n = {p.n}
                          </p>
                          <p>
                            {r.label} vs {c.label}
                          </p>
                          {p.exact_agreement !== null && (
                            <p>
                              Same score {formatPct(p.exact_agreement)} · same
                              pass/fail {formatPct(p.pass_agreement ?? 0)}
                            </p>
                          )}
                        </TooltipContent>
                      </Tooltip>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted-foreground">
        <span className="font-mono whitespace-nowrap">κ 0</span>
        <span
          aria-hidden
          className="h-1.5 w-28 rounded-full"
          style={{
            background: `linear-gradient(to right, var(--card), color-mix(in oklch, var(--accent) ${MAX_MIX}%, var(--card)))`,
            boxShadow: "inset 0 0 0 1px var(--border)",
          }}
        />
        <span className="font-mono">1</span>
        <span className="ml-2">Brackets: 95% bootstrap interval</span>
      </div>
    </div>
  );
}

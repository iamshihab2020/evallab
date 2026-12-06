"use client";

import { CalendarClock, TriangleAlert } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  formatDay,
  isWatched,
  providerName,
  tone,
  useRetirements,
  whenPhrase,
} from "@/lib/retirements";
import type {
  RetirementAgentRef,
  RetirementMatch,
  RetirementNotice,
  Retirements,
  RunDetail,
} from "@/lib/types";
import { useAccess } from "@/lib/use-access";

/**
 * One retirement: the model, the date, the provider's suggested replacement
 * and where that came from. ``lead`` says whose model it is.
 */
function NoticeAlert({
  notice,
  lead,
  nameOnly,
  children,
}: {
  notice: RetirementNotice;
  lead?: string;
  /** Matched on the model string alone: the import named no provider. */
  nameOnly?: boolean;
  children?: ReactNode;
}) {
  const variant = tone(notice);
  const Icon = variant === "default" ? CalendarClock : TriangleAlert;
  const provider = providerName(notice.provider);
  return (
    <Alert variant={variant}>
      <Icon aria-hidden />
      <AlertTitle>
        {lead}
        <code className="font-mono text-[13px]">{notice.model}</code>
        {lead ? ", " : " "}
        {whenPhrase(notice)}.
      </AlertTitle>
      <AlertDescription>
        <p>
          {notice.replacement ? (
            <>
              Suggested replacement:{" "}
              <code className="font-mono text-foreground">
                {notice.replacement}
              </code>
              .{" "}
            </>
          ) : (
            `${provider} names no replacement. `
          )}
          Source:{" "}
          <a
            href={notice.source_url}
            target="_blank"
            rel="noreferrer"
            className="underline underline-offset-4 hover:text-foreground"
          >
            {provider}
          </a>
          , checked {formatDay(notice.checked_on)}.
        </p>
        {notice.note && <p className="text-xs">{notice.note}</p>}
        {nameOnly && (
          <p className="text-xs">
            Matched on the model name alone: the import named no provider.
          </p>
        )}
        {children}
      </AlertDescription>
    </Alert>
  );
}

/** "Retirement list last checked N days ago", once that is over 30 days. */
function StaleLine({ data }: { data: Retirements }) {
  if (!data.stale || data.days_since_check === null) return null;
  return (
    <p className="text-xs text-muted-foreground">
      Retirement list last checked {data.days_since_check} days ago, so a recent
      retirement may be missing.
    </p>
  );
}

/** Agents list: every watched retirement some agent uses. */
export function AgentsRetirementBanner() {
  const { data } = useRetirements();
  if (!data) return null;
  const shown = data.matches.filter((m) => m.agents.length > 0 && isWatched(m));
  if (shown.length === 0 && !data.stale) return null;
  return (
    <div className="mb-6 space-y-3 fade-up">
      {shown.map((m) => (
        <NoticeAlert key={`${m.provider}/${m.model}`} notice={m}>
          <p>
            Used by{" "}
            {m.agents.map((a, i) => (
              <span key={a.id}>
                {i > 0 && ", "}
                <Link
                  href={`/agents/${a.id}`}
                  className="text-foreground underline underline-offset-4"
                >
                  {a.name}
                </Link>
              </span>
            ))}
            .
          </p>
        </NoticeAlert>
      ))}
      <StaleLine data={data} />
    </div>
  );
}

/** Agent page: this agent's model, with a way to start a swap to the replacement. */
export function AgentRetirementBanner({ agentId }: { agentId: string }) {
  const { data } = useRetirements();
  if (!data) return null;
  const match = data.matches.find(
    (m) => isWatched(m) && m.agents.some((a) => a.id === agentId),
  );
  const ref = match?.agents.find((a) => a.id === agentId);
  if ((!match || !ref) && !data.stale) return null;
  return (
    <div className="mb-6 space-y-3 fade-up">
      {match && ref && (
        <NoticeAlert
          notice={match}
          lead="This agent's model, "
          nameOnly={ref.matched_on === "name"}
        >
          <SwapAction match={match} agent={ref} />
        </NoticeAlert>
      )}
      <StaleLine data={data} />
    </div>
  );
}

/**
 * The next step towards a swap to the replacement. A swap needs a run on each
 * model over the same frozen cases with the same judge, so: pair the runs if
 * both exist, else replay the agent's latest run through the replacement, else
 * (the replacement cannot be called from this server) import its outputs.
 */
function SwapAction({
  match,
  agent,
}: {
  match: RetirementMatch;
  agent: RetirementAgentRef;
}) {
  const { readOnly, customEndpoints } = useAccess();
  const replacement = match.replacement;
  if (readOnly || !replacement) return null;

  const hint = (text: ReactNode) => <p className="text-xs">{text}</p>;
  const row = (button: ReactNode, text: ReactNode) => (
    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2">
      {button}
      {hint(text)}
    </div>
  );

  if (agent.latest_run_id && agent.swap_run_id) {
    if (agent.swap_run_status === "completed") {
      return row(
        <Button asChild size="sm">
          <Link
            href={`/swaps/new?baseline=${agent.latest_run_id}&candidate=${agent.swap_run_id}`}
          >
            Start a swap
          </Link>
        </Button>,
        <>
          Compares the latest run with the run on{" "}
          <code className="font-mono">{replacement}</code>.
        </>,
      );
    }
    return row(
      <Button asChild size="sm" variant="outline">
        <Link href={`/runs/${agent.swap_run_id}`}>View the replay</Link>
      </Button>,
      <>
        The run on <code className="font-mono">{replacement}</code> is still
        going. Come back when it ends to start the swap.
      </>,
    );
  }

  if (!agent.latest_run_id) {
    return hint(
      "Run or import this agent once, with a current judge, to compare it with the replacement.",
    );
  }

  // A Groq replacement can be called here; another provider's needs a
  // custom endpoint, or its outputs imported.
  const onGroq = match.provider === "groq";
  if (!onGroq && !customEndpoints) {
    return row(
      <Button asChild size="sm" variant="outline">
        <Link href="/swaps/import">Import its outputs</Link>
      </Button>,
      <>
        This server calls Groq models only, so outputs from{" "}
        <code className="font-mono">{replacement}</code> have to be imported.
      </>,
    );
  }
  const params = new URLSearchParams({
    replay: replacement,
    via: onGroq ? "groq" : "endpoint",
  });
  return row(
    <Button asChild size="sm">
      <Link href={`/runs/${agent.latest_run_id}?${params}`}>Start a swap</Link>
    </Button>,
    <>
      Replays the latest run&apos;s inputs through{" "}
      <code className="font-mono">{replacement}</code>, scored by the same
      judge, so the two runs can be compared.
    </>,
  );
}

/** Run page: the run's agent or judge model, where either is retiring. */
export function RunRetirementNotes({ run }: { run: RunDetail }) {
  const shown = run.retirements.filter(isWatched);
  if (shown.length === 0) return null;
  return (
    <div className="space-y-3 fade-up">
      {shown.map((n) => (
        <NoticeAlert
          key={n.role}
          notice={n}
          lead={
            n.role === "agent"
              ? "This run's agent model, "
              : "This run's judge, "
          }
          nameOnly={n.matched_on === "name"}
        />
      ))}
    </div>
  );
}

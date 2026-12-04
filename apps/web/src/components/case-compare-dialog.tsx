"use client";

import type { RefObject } from "react";

import { Markdown } from "@/components/markdown";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { CaseResult } from "@/lib/types";

/** One case's result in each of two runs. */
export type CasePair = { a: CaseResult; b: CaseResult };

/** The user's message, cut from the prompt the agent was sent. */
export function extractInput(cr: CaseResult): string {
  if (!cr.agent_prompt_sent) return cr.error || "—";
  const idx = cr.agent_prompt_sent.indexOf("USER:\n");
  return idx >= 0 ? cr.agent_prompt_sent.slice(idx + 6) : cr.agent_prompt_sent;
}

/**
 * One case side by side: each run's output and the judge's reasoning. Used by
 * Compare and by a swap's flipped cases.
 */
export function CaseCompareDialog({
  open,
  onClose,
  labels = ["Run A", "Run B"],
  input,
  returnFocus,
}: {
  open: CasePair | null;
  onClose: () => void;
  labels?: [string, string];
  /** The case's text, when the caller has it frozen; else cut from the prompt. */
  input?: string | null;
  /** The dialog has no trigger element, so it can't restore focus by itself. */
  returnFocus?: RefObject<HTMLElement | null>;
}) {
  return (
    <Dialog open={!!open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent
        className="sm:max-w-4xl max-h-[80vh] overflow-y-auto"
        onCloseAutoFocus={(e) => {
          e.preventDefault();
          returnFocus?.current?.focus();
        }}
      >
        <DialogHeader>
          <DialogTitle>Case comparison</DialogTitle>
        </DialogHeader>
        {open && (
          <div className="space-y-4 text-sm">
            <p className="font-medium whitespace-pre-wrap break-words">
              {input ?? extractInput(open.a)}
            </p>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <CaseSide label={labels[0]} cr={open.a} />
              <CaseSide label={labels[1]} cr={open.b} />
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function CaseSide({ label, cr }: { label: string; cr: CaseResult }) {
  return (
    <div className="space-y-2 rounded border p-3">
      <div className="flex items-center justify-between">
        <p className="font-semibold">{label}</p>
        {cr.error ? (
          <Badge variant="destructive">err</Badge>
        ) : (
          <Badge variant="secondary">score {cr.judge_score}</Badge>
        )}
      </div>
      {cr.error ? (
        <pre className="text-xs text-destructive whitespace-pre-wrap">
          {cr.error}
        </pre>
      ) : (
        <>
          <div>
            <p className="text-xs text-muted-foreground">Output</p>
            {cr.agent_output && (
              <Markdown text={cr.agent_output} className="text-sm" />
            )}
          </div>
          {cr.judge_reasoning && (
            <div>
              <p className="text-xs text-muted-foreground">Judge</p>
              <Markdown text={cr.judge_reasoning} className="text-sm" />
            </div>
          )}
        </>
      )}
    </div>
  );
}

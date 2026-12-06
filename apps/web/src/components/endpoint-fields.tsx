"use client";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { EndpointInput } from "@/lib/types";

/**
 * What the endpoint fields hold while being typed. The key lives here, in
 * component state, and nowhere else: not in storage, not in the URL, and not
 * on the server after the run ends.
 */
export type EndpointDraft = { base_url: string; api_key: string; rpm: string };

export function emptyEndpoint(privateOk: boolean): EndpointDraft {
  return {
    base_url: privateOk ? "http://localhost:11434/v1" : "",
    api_key: "",
    rpm: "60",
  };
}

/** The request body, or a sentence saying what is missing. */
export function endpointInput(d: EndpointDraft): EndpointInput | string {
  if (!d.base_url.trim()) return "Give the endpoint's base URL.";
  if (!d.api_key) return "Give the endpoint's key.";
  const rpm = Number(d.rpm);
  if (!Number.isInteger(rpm) || rpm < 1 || rpm > 10_000) {
    return "Requests per minute must be a whole number from 1 to 10,000.";
  }
  return { base_url: d.base_url.trim(), api_key: d.api_key, rpm };
}

/**
 * Base URL, key and requests per minute for an OpenAI-compatible endpoint.
 * With ``fixedUrl`` the address is shown, not edited: a retry must call the
 * run's own address.
 */
export function EndpointFields({
  value,
  onChange,
  privateOk,
  fixedUrl,
  idPrefix,
}: {
  value: EndpointDraft;
  onChange: (next: EndpointDraft) => void;
  /** The server allows http and private addresses. */
  privateOk: boolean;
  fixedUrl?: string;
  idPrefix: string;
}) {
  const set = (patch: Partial<EndpointDraft>) =>
    onChange({ ...value, ...patch });
  return (
    <div className="space-y-4">
      <div className="space-y-1.5">
        <Label htmlFor={`${idPrefix}-url`}>Base URL</Label>
        {fixedUrl ? (
          <p id={`${idPrefix}-url`} className="font-mono text-sm break-all">
            {fixedUrl}
          </p>
        ) : (
          <>
            <Input
              id={`${idPrefix}-url`}
              value={value.base_url}
              onChange={(e) => set({ base_url: e.target.value })}
              placeholder="https://api.example.com/v1"
              spellCheck={false}
              autoComplete="off"
              className="font-mono"
            />
            <p className="text-xs text-muted-foreground">
              {privateOk
                ? "Ollama serves at http://localhost:11434/v1 and vLLM at http://localhost:8000/v1 by default."
                : "https only. This server refuses private and local addresses."}
            </p>
          </>
        )}
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-[1fr_9rem]">
        <div className="space-y-1.5">
          <Label htmlFor={`${idPrefix}-key`}>Key</Label>
          <Input
            id={`${idPrefix}-key`}
            type="password"
            value={value.api_key}
            onChange={(e) => set({ api_key: e.target.value })}
            autoComplete="off"
            spellCheck={false}
            className="font-mono"
          />
          <p className="text-xs text-muted-foreground">
            Used for this run only. Never stored.
            {privateOk && " Ollama ignores it, so any text will do."}
          </p>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${idPrefix}-rpm`}>Requests / min</Label>
          <Input
            id={`${idPrefix}-rpm`}
            type="number"
            inputMode="numeric"
            min={1}
            max={10000}
            value={value.rpm}
            onChange={(e) => set({ rpm: e.target.value })}
            className="font-mono"
          />
        </div>
      </div>
    </div>
  );
}

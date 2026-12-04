"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { RetirementNotice, Retirements } from "@/lib/types";

/** A retirement is shown from this many days before the date. */
export const WATCH_DAYS = 90;
/** ...and as a warning from this many. */
export const WARN_DAYS = 30;

export function useRetirements() {
  return useQuery({
    queryKey: ["retirements"],
    queryFn: () => api<Retirements>("/api/v1/retirements"),
    // The list changes when the file does, and the day count once a day.
    staleTime: 10 * 60_000,
  });
}

export function isWatched(n: Pick<RetirementNotice, "days_left">): boolean {
  return n.days_left <= WATCH_DAYS;
}

export function tone(
  n: Pick<RetirementNotice, "days_left" | "retired">,
): "default" | "warning" | "destructive" {
  if (n.retired) return "destructive";
  return n.days_left <= WARN_DAYS ? "warning" : "default";
}

const DAY_FMT = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  year: "numeric",
  // The API's dates are UTC days; read in local time, 2027-01-14 would show
  // as 13 Jan anywhere west of Greenwich.
  timeZone: "UTC",
});

/** "2027-01-14" -> "14 Jan 2027" (in the browser's language). */
export function formatDay(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  return DAY_FMT.format(new Date(Date.UTC(y, m - 1, d)));
}

const PROVIDER_NAMES: Record<string, string> = {
  groq: "Groq",
  openai: "OpenAI",
};

export function providerName(key: string): string {
  return PROVIDER_NAMES[key] ?? key;
}

/** "retires on 14 Jan 2027, in 40 days" / "retired today, ..." / "retired on 16 Aug 2026". */
export function whenPhrase(n: RetirementNotice): string {
  const day = formatDay(n.retires_on);
  if (n.days_left > 1) return `retires on ${day}, in ${n.days_left} days`;
  if (n.days_left === 1) return `retires tomorrow, ${day}`;
  if (n.days_left === 0) return `retired today, ${day}`;
  return `retired on ${day}`;
}

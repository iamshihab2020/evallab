"use client";

import { ArrowUpRight } from "lucide-react";
import Link from "next/link";

import {
  FeaturedComparison,
  useFeaturedPair,
} from "@/components/featured-comparison";
import { StepRail } from "@/components/step-rail";

const AREAS = [
  {
    href: "/runs",
    title: "Runs",
    body: "Every run with its pass rate, score spread, cost, failure patterns and a reproducible manifest.",
  },
  {
    href: "/compare",
    title: "Compare",
    body: "Two runs side by side, case by case, with a sign test on the cases that flipped.",
  },
  {
    href: "/studies",
    title: "Studies",
    body: "Judges against judges and against people: weighted κ with intervals.",
  },
  {
    href: "/test-sets",
    title: "Test sets",
    body: "Inputs with the behaviour each one should get. Three seeded domains.",
  },
  {
    href: "/agents",
    title: "Agents",
    body: "Versioned prompts and models. Editing one keeps the old runs reproducible.",
  },
];

/** Ways into the app, led by a real comparison when the data has one. */
export function Explore() {
  const pair = useFeaturedPair();
  return (
    <div className="space-y-8">
      {pair ? <FeaturedComparison /> : <StepRail />}
      <ul className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
        {AREAS.map((a) => (
          <li key={a.href} className="bg-card">
            <Link
              href={a.href}
              className="group flex h-full flex-col gap-1.5 px-5 py-4 transition-colors hover:bg-secondary/40 focus-visible:bg-secondary/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
            >
              <span className="flex items-center justify-between text-sm font-medium">
                {a.title}
                <ArrowUpRight
                  aria-hidden
                  className="h-3.5 w-3.5 text-muted-foreground transition-colors group-hover:text-foreground"
                />
              </span>
              <span className="text-sm leading-relaxed text-muted-foreground">
                {a.body}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

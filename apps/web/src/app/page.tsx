import { Effects } from "@animate-ui/react/primitives/effects/effect";
import Link from "next/link";

import { Explore } from "@/components/landing/explore";
import { FeaturedStudy } from "@/components/landing/featured-study";
import { SignTestDemo } from "@/components/landing/sign-test-demo";
import { Button } from "@/components/ui/button";

// The static sections render on the server, so a reader sees the problem and
// the method at once, even while the free-tier API is still waking up. Only
// the study and the demo data are fetched in the browser.

const PROBLEMS = [
  {
    title: "Is the difference real?",
    body: "Prompt B passes three more cases than prompt A. On 30 cases that can be chance, and most eval dashboards show the delta and stop there.",
  },
  {
    title: "Is the judge right?",
    body: "An LLM judge is cheap and fast, but it is rarely checked against people. If it is wrong, every score built on it is wrong too.",
  },
  {
    title: "Does a cheaper judge change the answer?",
    body: "A smaller judge costs about half as much per call. That saving is only free if it still picks the same winning prompt.",
  },
];

const METHOD = [
  {
    title: "Test set",
    body: "Inputs, each with a written expected behaviour.",
  },
  {
    title: "Run",
    body: "The agent answers every input. A judge model scores each answer 1–5 on a fixed rubric (accuracy, completeness, tone, safety); 4 or more passes. Each run stores its full configuration and a hash of it.",
  },
  {
    title: "Compare",
    body: "Two runs, case by case. An exact sign test on the cases that flipped between pass and fail says whether the gap is likely real.",
  },
  {
    title: "Calibrate",
    body: "A person scores the same outputs blind. Agreement is quadratic-weighted Cohen’s κ with a 95% bootstrap interval. Stored outputs can be re-scored by another judge without calling the agent again.",
  },
];

export default function Home() {
  return (
    <div className="mx-auto max-w-6xl space-y-24">
      <section className="grid grid-cols-1 items-center gap-x-12 gap-y-10 pt-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,27rem)]">
        <div className="space-y-6">
          <h1 className="font-display text-4xl leading-[1.12] sm:text-[2.75rem]">
            Measure what your prompts actually do, and check the judge that
            measures them.
          </h1>
          <p className="max-w-xl text-base leading-relaxed text-muted-foreground">
            EvalLab runs LLM agents against test sets, scores every answer with
            an LLM judge and tells you when the gap between two prompts could be
            noise. Then it measures the judge itself against human scores.
          </p>
          <div className="flex flex-wrap gap-3">
            <Button asChild variant="primary" size="lg">
              <Link href="#study">Read the judge study</Link>
            </Button>
            <Button asChild variant="outline" size="lg">
              <Link href="#explore">Explore the app</Link>
            </Button>
          </div>
        </div>
        <SignTestDemo />
      </section>

      <section aria-labelledby="problem-title" className="space-y-8">
        <h2 id="problem-title" className="font-display text-2xl">
          Three questions a pass rate can&apos;t answer
        </h2>
        <ul className="grid grid-cols-1 gap-x-10 gap-y-8 sm:grid-cols-3">
          {PROBLEMS.map((p) => (
            <li key={p.title} className="space-y-2 border-t border-border pt-4">
              <h3 className="text-base font-medium">{p.title}</h3>
              <p className="text-sm leading-relaxed text-muted-foreground">
                {p.body}
              </p>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="method-title" className="space-y-8">
        <h2 id="method-title" className="font-display text-2xl">
          How a measurement is made
        </h2>
        <Effects
          asChild
          inView
          holdDelay={90}
          slide={{ offset: 12 }}
          blur={{ initialBlur: 4 }}
        >
          <ol className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2 lg:grid-cols-4">
            {METHOD.map((m, i) => (
              <li key={m.title} className="space-y-2 bg-card px-5 py-5">
                <p className="font-mono text-xs tabular-nums text-muted-foreground">
                  Step {i + 1}
                </p>
                <h3 className="text-sm font-medium">{m.title}</h3>
                <p className="text-sm leading-relaxed text-muted-foreground">
                  {m.body}
                </p>
              </li>
            ))}
          </ol>
        </Effects>
      </section>

      <section
        id="study"
        aria-labelledby="study-title"
        className="scroll-mt-24 space-y-8"
      >
        <h2 id="study-title" className="eyebrow">
          The judge study
        </h2>
        <FeaturedStudy />
      </section>

      <section
        id="explore"
        aria-labelledby="explore-title"
        className="scroll-mt-24 space-y-8"
      >
        <h2 id="explore-title" className="font-display text-2xl">
          Explore the app
        </h2>
        <Explore />
      </section>
    </div>
  );
}

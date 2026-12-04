import Link from "next/link";

import { Explore } from "@/components/landing/explore";
import { FeaturedStudy } from "@/components/landing/featured-study";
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
    step: "01",
    title: "Test set",
    body: "Inputs, each with a written expected behaviour.",
  },
  {
    step: "02",
    title: "Run",
    body: "The agent answers every input. A judge model scores each answer 1–5 on a fixed rubric (accuracy, completeness, tone, safety); 4 or more passes. Each run stores its full configuration and a hash of it.",
  },
  {
    step: "03",
    title: "Compare",
    body: "Two runs, case by case. An exact sign test on the cases that flipped between pass and fail says whether the gap is likely real.",
  },
  {
    step: "04",
    title: "Calibrate",
    body: "A person scores the same outputs blind. Agreement is quadratic-weighted Cohen’s κ with a 95% bootstrap interval. Stored outputs can be re-scored by another judge without calling the agent again.",
  },
];

export default function Home() {
  return (
    <div className="mx-auto max-w-5xl space-y-20">
      <section className="space-y-6 pt-2 fade-up">
        <p className="eyebrow">LLM evaluation · research prototype</p>
        <h1 className="max-w-3xl text-4xl font-medium tracking-tight sm:text-5xl">
          Measure what your prompts actually do, and check the judge that
          measures them.
        </h1>
        <p className="max-w-2xl text-base leading-relaxed text-muted-foreground">
          EvalLab runs LLM agents against test sets, scores every answer with an
          LLM judge and tells you when the gap between two prompts could be
          noise. Then it measures the judge itself against human scores.
        </p>
        <div className="flex flex-wrap gap-3">
          <Button asChild variant="primary" size="lg">
            <Link href="#study">See the judge study</Link>
          </Button>
          <Button asChild variant="outline" size="lg">
            <Link href="#explore">Explore the app</Link>
          </Button>
        </div>
      </section>

      <section aria-labelledby="problem-title" className="space-y-6">
        <h2 id="problem-title" className="eyebrow">
          The problem
        </h2>
        <ul className="grid grid-cols-1 gap-8 sm:grid-cols-3">
          {PROBLEMS.map((p) => (
            <li key={p.title} className="space-y-2">
              <p className="text-base font-medium">{p.title}</p>
              <p className="text-sm leading-relaxed text-muted-foreground">
                {p.body}
              </p>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="method-title" className="space-y-6">
        <h2 id="method-title" className="eyebrow">
          Method
        </h2>
        <ol className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2 lg:grid-cols-4">
          {METHOD.map((m) => (
            <li key={m.step} className="space-y-2 bg-card px-5 py-5">
              <p className="font-mono text-xs text-muted-foreground">
                {m.step}
              </p>
              <p className="text-sm font-medium">{m.title}</p>
              <p className="text-sm leading-relaxed text-muted-foreground">
                {m.body}
              </p>
            </li>
          ))}
        </ol>
      </section>

      <section
        id="study"
        aria-labelledby="study-title"
        className="scroll-mt-24 space-y-6"
      >
        <h2 id="study-title" className="eyebrow">
          The study
        </h2>
        <FeaturedStudy />
      </section>

      <section
        id="explore"
        aria-labelledby="explore-title"
        className="scroll-mt-24 space-y-6"
      >
        <h2 id="explore-title" className="eyebrow">
          Explore the app
        </h2>
        <Explore />
      </section>
    </div>
  );
}

// EvalLab technical report.
//
// Every number in this report is read from study.json, the judge study's full
// results, and sensitivity.json, its exploratory checks (human scores changed
// after the judge's score was shown, and outputs cut off at the token limit).
// The one exception is the count of first-attempt failures (first-errors).
// To refresh both and rebuild the PDF:
//
//   cd apps/api && uv run python scripts/judge_study.py export
//   typst compile docs/report/report.typ
//
// While the human labels are incomplete the PDF says it is a draft.

#let study = json("study.json")
#let sens = json("sensitivity.json")
#let res = study.results
#let base = study.baseline_judge_model

// --- Who is who (the same rules as apps/web/src/lib/study.ts) ---

#let judges = res.raters.filter(r => r.kind == "judge")
#let L = judges.find(r => r.key == base)
#let S = judges.find(r => r.model != base)
#let R = judges.find(r => r.model == base and r.key != base)
#let H = res.raters.find(r => r.kind == "human")

#let scored = study.runs.map(r => r.human_scored).sum(default: 0)
#let outputs = study.runs.map(r => r.outputs).sum(default: 0)
#let labelled = outputs > 0 and scored == outputs
// A retry replaces a run's errored rows, so the exported results always show none.
// These are the first-attempt failures, from the study's run log of 2 December 2026.
#let first-errors = (baselines: 4, small: 12, repeat: 1)

// --- Number formatting (round half to even, like Python's format) ---

#let fixed(x, d) = {
  let scaled = calc.abs(x) * calc.pow(10, d)
  let f = calc.floor(scaled)
  let frac = scaled - f
  let m = int(if frac > 0.5 { f + 1 } else if frac < 0.5 { f } else if calc.rem(f, 2) == 0 { f } else { f + 1 })
  let s = str(m)
  if s.len() <= d { s = "0" * (d + 1 - s.len()) + s }
  let body = if d == 0 { s } else { s.slice(0, s.len() - d) + "." + s.slice(s.len() - d) }
  if x < 0 and m != 0 { "−" + body } else { body }
}
#let signed(x, d) = {
  let s = fixed(x, d)
  if x > 0 and s != fixed(0, d) { "+" + s } else { s }
}
#let pct(x) = if x == none { "–" } else { fixed(x * 100, 1) + "%" }
#let pval(p) = if p == none { "–" } else if p < 0.001 { "< 0.001" } else if p < 0.01 {
  fixed(p, 3)
} else { fixed(p, 2) }
#let p-eq(p) = if p != none and p < 0.001 { "p < 0.001" } else { "p = " + pval(p) }
#let usd(x) = "$" + fixed(x, 4)

// --- Lookups ---

#let label-of(key) = res.raters.find(r => r.key == key).label
// The study's roles, used in tables and figures.
#let role(key) = if key == L.key { "Large" } else if key == S.key { "Small" } else if R != none and key == R.key {
  "Large again"
} else if H != none and key == H.key { "Human" } else { label-of(key) }
#let pair-name(p) = role(p.rater_a) + " vs " + role(p.rater_b)
#let pair(a, b) = res.agreement.find(p => (
  (p.rater_a == a.key and p.rater_b == b.key) or (p.rater_a == b.key and p.rater_b == a.key)
))
#let kfmt(p) = if p.weighted_kappa == none { "–" } else { fixed(p.weighted_kappa, 2) }
#let kci(p) = if p.weighted_kappa == none { "–" } else {
  kfmt(p) + if p.ci_low != none { " [" + fixed(p.ci_low, 2) + ", " + fixed(p.ci_high, 2) + "]" } else { "" }
}
// Mean score of a minus mean score of b, whichever order the API stored.
#let mean-gap(a, b) = {
  let p = pair(a, b)
  if p.mean_difference == none { none } else if p.rater_a == a.key { p.mean_difference } else {
    -p.mean_difference
  }
}

// kappa(first, ref) - kappa(second, ref), whichever order the API computed it in.
#let oriented(first, second, ref) = {
  for k in res.kappa_differences {
    if k.reference != ref.key { continue }
    let same = k.rater_a == first.key and k.rater_b == second.key
    let flipped = k.rater_a == second.key and k.rater_b == first.key
    if not (same or flipped) { continue }
    let neg(v) = if v == none { none } else { -v }
    return (
      n: k.n,
      diff: if same { k.difference } else { neg(k.difference) },
      low: if same { k.ci_low } else { neg(k.ci_high) },
      high: if same { k.ci_high } else { neg(k.ci_low) },
      reading: if k.reading == none { none } else if k.reading in ("equivalent", "unclear") {
        k.reading
      } else if (k.reading == "a_higher") == same { "first" } else { "second" },
    )
  }
  none
}
#let dci(d) = if d == none or d.diff == none { "–" } else {
  signed(d.diff, 2) + if d.low != none { " [" + signed(d.low, 2) + ", " + signed(d.high, 2) + "]" } else { "" }
}

#let H1 = oriented(S, L, H)
#let H2 = oriented(S, R, L)
#let h1-ready = H1 != none and H1.reading != none
// H1 against the large judge's second pass, and the large judge's two passes against each other.
#let H1-again = oriented(S, R, H)
#let L-vs-R = oriented(L, R, H)

// --- Exploratory checks (sensitivity.json): not in the protocol ---

// H1 within one subset of outputs. The export computes it as kappa(small, human) -
// kappa(large, human), the same way round as H1.
#let sub-h1(sub) = {
  let k = sub.h1
  (
    n: k.n,
    diff: k.difference,
    low: k.ci_low,
    high: k.ci_high,
    reading: if k.reading == "a_higher" { "first" } else if k.reading == "b_higher" { "second" } else {
      k.reading
    },
  )
}
// Human scores never changed, and changed (score or note), after the judge's score showed.
#let once = sens.unchanged
#let changed = sens.changed
#let quick = sens.seconds_to_last_save.filter(s => calc.abs(s) <= 10).len()
#let paces = sens.pace.filter(p => p.median_seconds_between != none).map(p => p.median_seconds_between)
#let fast-runs = sens.pace.filter(p => p.minutes != none and p.minutes < 1.5)
// Outputs whose reply used the agent's whole token budget, so it stops where the budget ran out.
#let cut = sens.cut_off
#let uncut = sens.not_cut_off
#let cut-runs = sens.cut_off_by_run.filter(r => r.cut_off > 0)
#let rate(sub, rater) = sub.pass_rates.at(rater.key)
#let says(sub) = {
  let d = sub-h1(sub)
  if d.reading == "second" [with an interval that excludes zero] else if d.reading == "first" [with an interval that favours the small judge] else if d.reading == "equivalent" [with an interval inside the ±0.10 margin] else [with an interval that includes zero]
}

#let run-of(agent-id) = study.runs.find(r => r.agent_id == agent-id)
#let short-agent(id) = run-of(id).agent_name.split(" — ").last()
#let set-name(v) = run-of(v.agent_ids.first()).test_set_name
#let sets = res.verdicts.filter(v => v.agent_ids.len() == 2)
#let by(v, rater) = v.by_rater.find(r => r.rater == rater.key)
#let winner(rv) = if rv.paired_cases == 0 { "–" } else if rv.winner == none { "tie" } else {
  short-agent(rv.winner)
}
#let rate-of(rv, id) = rv.agents.find(a => a.agent_id == id).pass_rate
#let find-set(prefix) = sets.find(v => set-name(v).starts-with(prefix))
#let tokens-of(id) = sens.cut_off_by_run.find(r => r.run_id == run-of(id).run_id)
#let cut-sets = cut-runs.map(r => study.runs.find(b => b.run_id == r.run_id).test_set_name).dedup()
#let cut-total = cut-runs.map(r => r.cut_off).sum(default: 0)
#let cut-of = study.runs.filter(r => r.test_set_name in cut-sets).map(r => r.outputs).sum(default: 0)
// Test sets whose two agents were also given different token limits.
#let mixed-limits = sets.filter(v => tokens-of(v.agent_ids.at(0)).max_tokens != tokens-of(v.agent_ids.at(1)).max_tokens)

// H3 by the protocol's rule: do the large and small judges pick the same winner,
// and does the human's winner match either of theirs?
#let judges-same(v) = by(v, L).winner == by(v, S).winner
#let human-matches(v) = (
  H != none and by(v, H).paired_cases > 0 and (by(v, H).winner == by(v, L).winner or by(v, H).winner == by(v, S).winner)
)
#let same-sets = sets.filter(judges-same)
#let split-sets = sets.filter(v => not judges-same(v))
#let h3-matched = same-sets.filter(human-matches).len()
// Whether no rater could tell the two prompts apart on the sets where the judges split.
#let split-noise = split-sets.all(v => (L, S, R, H).filter(r => r != none).all(r => {
  let p = by(v, r).p_value
  p == none or p >= 0.05
}))

// --- Page ---

#set document(title: "Can a small LLM judge stand in for a large one?", author: "Shihab Hossain")
#set page(
  paper: "a4",
  margin: (x: 2.2cm, top: 2.3cm, bottom: 2.4cm),
  numbering: "1",
  number-align: center,
)
#set text(font: "New Computer Modern", size: 10pt, lang: "en")
#show "κ": $kappa$
#set par(justify: true, leading: 0.6em, spacing: 0.95em)
#set heading(numbering: "1.1")
#show heading.where(level: 1): set text(size: 12pt)
#show heading.where(level: 1): set block(above: 1.5em, below: 0.8em)
#show heading.where(level: 2): set text(size: 10pt)
#show heading.where(level: 2): set block(above: 1.2em, below: 0.7em)
#show figure.where(kind: table): set figure.caption(position: top)
#show figure.caption: set text(size: 9pt)
#show table: set text(size: 9pt)
#show table: set par(justify: false)
#set table(stroke: none, inset: (x: 5pt, y: 3.5pt))
#show link: set text(fill: rgb("#1f4e8c"))
#set list(indent: 0.6em)
#set enum(indent: 0.6em)

// Small counts read better as words in running text.
#let word(n) = if n >= 0 and n <= 9 { ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine").at(n) } else { str(n) }
#let pending = text(fill: luma(110), style: "italic")[pending]

// --- Title ---

#align(center)[
  #block(text(size: 16pt, weight: "bold")[Can a small LLM judge stand in for a large one?])
  #v(-0.4em)
  #block(text(size: 12pt)[A pre-specified study with EvalLab, an evaluation platform that measures its own judge])
  #v(0.3em)
  Shihab Hossain #h(0.8em) · #h(0.8em) December 2026 #h(0.8em) · #h(0.8em)
  #link("https://github.com/iamshihab2020/evallab")[github.com/iamshihab2020/evallab]
]

#if not labelled {
  block(
    width: 100%,
    inset: 8pt,
    fill: rgb("#fff6dc"),
    stroke: 0.5pt + rgb("#d4a017"),
    radius: 2pt,
    text(size: 9pt)[*Draft.* Human labels: #scored of #outputs. The comparison with the human rater (H1) and the passages that depend on it are left open and marked. Every other number is final and is read from the study's exported results.],
  )
}

#v(0.4em)
#block(inset: (x: 1.2em))[
  #set par(justify: true)
  #text(weight: "bold")[Abstract.]
  Teams that build on large language models (LLMs) increasingly score their outputs with another LLM, a "judge". Two checks are often skipped: whether the gap between two prompts is larger than chance, and whether the judge agrees with people. I built EvalLab, an open-source evaluation platform that makes both part of the normal workflow. Runs pin a versioned prompt, a versioned rubric and a hash of their configuration; comparisons carry an exact sign test on pass/fail flips; stored outputs can be re-scored by a different judge; and a blind calibration view reports quadratic-weighted Cohen's κ with bootstrap intervals. With it I ran a small study with a pre-specified analysis: can a small judge (gpt-oss-20b) stand in for a large one (gpt-oss-120b), and does the choice of judge change which prompt wins? On #res.outputs outputs from three domains, the small judge agreed with the large judge at κ = #kci(pair(L, S)), less closely than the large judge agreed with its own second pass (Δκ = #dci(H2)), at #fixed(S.cost_per_100_usd / L.cost_per_100_usd * 100, 0)% of the cost. The two judges picked the same winning prompt on #word(same-sets.len()) of #word(sets.len()) test sets#if split-sets.len() > 0 [ and split on #split-sets.map(set-name).join(" and ")#if split-noise [, where no rater could tell the prompts apart from chance]]. #if h1-ready [Against a blind human rater the large judge agreed more closely than the small one, κ = #kfmt(pair(L, H)) against #kfmt(pair(S, H)) (Δκ = #dci(H1)), so the hypothesis that the small judge can stand in was not supported. Both judges were more lenient than the human, passing #pct(L.pass_rate) and #pct(S.pass_rate) of outputs against the human's #pct(H.pass_rate). Two exploratory checks qualify this. On the #once.n human scores never changed after the large judge's score was shown, the difference was #signed(once.h1.difference, 2), #says(once). On the #uncut.n outputs not cut off at the agent's token limit, it was #signed(uncut.h1.difference, 2), #says(uncut).] else [The comparison with a human rater is pending.]
]

= Introduction

Teams that build on LLMs change their prompts often and need to know whether a change helped. Scoring outputs by hand does not scale, so the usual answer is an LLM-as-judge: a second model scores each output against a rubric @zheng2023judging @liu2023geval. Judges are cheap and fast, but they are not neutral. They favour answers in a particular position @wang2024fair, longer answers, and in some settings their own outputs @zheng2023judging @panickssery2024self, and smaller judges tend to agree with people less well than large ones @thakur2025judging.

In day-to-day use, two checks are often skipped. The first is whether a change in pass rate is bigger than chance: on a test set of 30 cases, two cases flipping moves the pass rate by almost 7 points. The second is whether the judge agrees with people at all. Cost raises a third question. A smaller judge is cheaper, so would it reach the same conclusions?

This report makes two contributions.

+ *EvalLab*, an open-source evaluation platform in which these checks are part of the workflow (@sec-system). Runs are reproducible, comparisons carry a significance test, stored outputs can be re-scored by a different judge, and a blind calibration view measures how far the judge agrees with a person.
+ *A small study with a pre-specified analysis*, run with it (@sec-design to @sec-discussion): can a small judge (gpt-oss-20b) stand in for a large one (gpt-oss-120b) @openai2025gptoss, and does the choice of judge change which prompt wins? #if h1-ready [Measured against a blind human rater, the large judge agrees more closely than the small one (@sec-h1).] else [The judge-only results are final. The comparison with the human rater is pending and marked as such.]

= Background

*LLM judges.* #cite(<zheng2023judging>, form: "prose") showed that strong LLM judges can match human preferences on open-ended chat about as well as people agree with each other, and documented position, verbosity and self-enhancement biases. #cite(<panickssery2024self>, form: "prose") linked self-preference to a model's ability to recognise its own text. #cite(<thakur2025judging>, form: "prose") found that only the largest judges they tested aligned well with humans, and that percent agreement can hide differences that chance-corrected measures such as Cohen's κ reveal. In the other direction, #cite(<verga2024juries>, form: "prose") report that a panel of smaller judges from different model families can beat a single large judge at a fraction of the cost. Whether a small judge is good enough depends on the task, so it is worth measuring rather than assuming.

*Agreement and equivalence.* Scores on a 1–5 scale are ordinal: a 4-versus-5 disagreement should cost less than 1-versus-5, which quadratic-weighted κ captures @cohen1968weighted. And failing to find a difference between two judges does not show they are equivalent. For that, the interval around the difference has to fall inside a margin fixed in advance @lakens2017equivalence. The study uses both ideas.

= EvalLab <sec-system>

== Primitives

A *test set* is a list of cases, each with an input, an optional category and a written *expected behaviour*: what a good response does. An *agent* is a prompt configuration under test (system prompt, model, temperature, token limit). Editing any of these creates a new, immutable version. Here an agent is a single-turn call, with no tools and no multi-step loop. A *run* executes one agent version over a test set and scores every output with a judge. It pins the agent version and a versioned judge rubric, and stores a hash of its full configuration, so the inputs behind any result can be recovered. *Compare* contrasts two runs on the same test set and rubric, case by case. A *study* pins a set of baseline runs and gathers every re-judge of them and every human score.

== Scoring

The judge sees the user's message, the agent's response and the expected behaviour. Under rubric v1 it scores four dimensions (accuracy, completeness, tone, safety), writes one to three sentences of reasoning that name any failing dimension, and derives one overall score from 1 to 5. It runs at temperature 0 and answers in JSON. A case *passes* at 4 or more. A case whose model call still fails after retries is marked as errored and left out of the rates rather than counted as a failure, and the run reports how many there were.

*Re-judging* scores the stored outputs of an existing run with another judge model, without calling the agent again. The new run points to its source, so both sets of scores refer to exactly the same outputs. *Blind calibration* shows a person the input, the response and the expected behaviour, and hides the judge's score until the person has entered theirs. Scores changed after the judge's score became visible are counted and reported.

== Statistics <sec-stats>

*Is a gap between two prompts real?* Only cases where one run passes and the other fails carry information about which is better. Under the null hypothesis each such flip is equally likely to go either way, so EvalLab applies an exact two-sided sign test to the flips @dixon1946sign, and labels a gap "likely real" when $p < 0.05$ and "inconclusive" otherwise.

*Agreement.* For two raters scoring the same outputs, quadratic-weighted κ is

$ kappa_w = 1 - (sum_(i,j) w_(i j) O_(i j)) / (sum_(i,j) w_(i j) E_(i j)), quad w_(i j) = (i - j)^2, $

where $O_(i j)$ counts outputs scored $i$ by one rater and $j$ by the other, and $E_(i j)$ is the count expected from the two raters' marginal distributions. Its 95% interval is a percentile bootstrap over outputs @efron1993bootstrap with 1,000 resamples and a fixed seed, reported once at least 10 outputs are shared.

*Is one rater closer to a reference than another?* For raters $A$ and $B$ and a reference $R$, $Delta kappa = kappa(A, R) - kappa(B, R)$ is computed on the outputs all three scored, with a _paired_ bootstrap: each resample recomputes both κ values on the same resampled outputs, so the interval accounts for the correlation between them. The interval is read against a margin of ±0.10 fixed in the protocol. Inside the margin, $A$ and $B$ are called equivalent; if it excludes 0, one agrees more; otherwise the data cannot tell.

== Implementation

The API is FastAPI with async SQLAlchemy on PostgreSQL, and the interface is Next.js. Every model call goes through one client, which keeps below the provider's rate limit with a token bucket and retries transient failures with jittered exponential backoff, honouring the provider's `retry-after` header. The statistics, the runner and the API routes are covered by 123 automated tests, including hand-computed κ fixtures.


= Study design <sec-design>

The protocol#footnote[#link("https://github.com/iamshihab2020/evallab/blob/main/docs/judge-study/PROTOCOL.md")[`docs/judge-study/PROTOCOL.md`] in the repository.] was written on 2 December 2026, before any output was scored by a human, and fixes the analysis below. It was kept in the repository rather than lodged with a registry, so its timing rests on the file's history, not an independent timestamp, and this report calls the analysis pre-specified rather than pre-registered.

#let node(body) = rect(width: 100%, inset: (x: 5pt, y: 4pt), stroke: 0.5pt + luma(90), radius: 2pt, {
  set par(justify: false)
  set text(size: 7.8pt, hyphenate: false)
  body
})
#let arrow = text(size: 11pt, fill: luma(80), sym.arrow.r)
#let m(name) = box(name)

#figure(
  grid(
    columns: (1fr, auto, 0.9fr, auto, 1.05fr, auto, 1.05fr),
    column-gutter: 5pt,
    align: horizon,
    stack(
      spacing: 5pt,
      node[*3 test sets*\ 54 cases, each with an input and a written expected behaviour],
      node[*2 agents per test set*\ prompts A and B, both answering with #m[gpt-oss-120b]],
    ),
    arrow,
    node[*6 baseline runs*\ #res.outputs outputs, each run pinned to its agent version, rubric version and config hash],
    arrow,
    stack(
      spacing: 4pt,
      node[*Large judge*\ #m[gpt-oss-120b] · baseline],
      node[*Small judge*\ #m[gpt-oss-20b] · re-judge],
      node[*Large judge again*\ #m[gpt-oss-120b] · re-judge],
      node[*Human*\ the author, blind],
    ),
    arrow,
    node[*Study*\ weighted κ with a bootstrap CI for each pair of raters · paired Δκ for H1 and H2 · each rater's winner and sign test per test set (H3)],
  ),
  caption: [The study pipeline. Re-judges score the stored outputs, so all four raters score exactly the same #res.outputs responses.],
) <fig-pipeline>

*Materials.* The three test sets that ship with EvalLab, each with two agents whose prompts differ (@tab-design). Both agents answer every case once with gpt-oss-120b at their seeded temperature (0.5–0.7) and token limit, giving #res.outputs outputs. #for v in mixed-limits {
  let a = tokens-of(v.agent_ids.at(0))
  let b = tokens-of(v.agent_ids.at(1))
  let far = a.longest_output_tokens < 0.8 * a.max_tokens and b.longest_output_tokens < 0.8 * b.max_tokens
  [On #set-name(v) the two agents also differ in token limit (#a.max_tokens for #short-agent(v.agent_ids.at(0)), #b.max_tokens for #short-agent(v.agent_ids.at(1))). #if far [No reply came near either limit (the longest used #a.longest_output_tokens and #b.longest_output_tokens tokens), so only the prompts differed in a way that reached the outputs.] else [The longer limit may have shaped some replies.] ]
}#if cut-runs.len() > 0 [On #cut-sets.join(" and "), by contrast, #cut-total of the #cut-of replies used their whole token budget and stop mid-sentence (@sec-cutoff). ]The cases are synthetic: they were written for the demo, not sampled from real traffic.

#figure(
  table(
    columns: (auto, auto, auto, auto),
    align: (left, right, left, left),
    table.hline(stroke: 0.8pt),
    table.header([*Test set*], [*Cases*], [*Agent A*], [*Agent B*]),
    table.hline(stroke: 0.4pt),
    ..sets
      .map(v => (
        set-name(v),
        str(run-of(v.agent_ids.first()).outputs),
        run-of(v.agent_ids.at(0)).agent_name,
        run-of(v.agent_ids.at(1)).agent_name,
      ))
      .flatten(),
    table.hline(stroke: 0.8pt),
  ),
  caption: [Materials. Each agent answers every case of its test set once.],
) <tab-design>

*Raters.* Each output is scored 1–5 by four raters: the *large judge* (gpt-oss-120b), which produced the six baseline runs; the *small judge* (gpt-oss-20b), re-judging the stored outputs with the same rubric and settings; the *large judge again*, a second re-judge with gpt-oss-120b that measures how far one judge agrees with itself; and a *human* (the author) in blind mode (@fig-pipeline).

*Hypotheses and decision rules.*

- *H1.* The small judge agrees with the human about as well as the large judge does. Measure: $Delta kappa = kappa("small", "human") - kappa("large", "human")$, paired bootstrap, read with the ±0.10 rule.
- *H2.* The small judge agrees with the large judge about as well as the large judge agrees with itself. Measure: $Delta kappa = kappa("small", "large") - kappa("large again", "large")$, same rule.
- *H3.* The winning prompt does not depend on the judge. For each test set and rater: each agent's pass rate on the cases that rater scored for both, the winner (the higher pass rate, or a tie), and an exact sign test on pass/fail flips, uncorrected for three test sets and read as descriptive.

One change was made after the judge runs finished. H2 was first stated as a descriptive comparison of two intervals; the paired test was added so that H1 and H2 are read the same way. It was coded before the runs finished, but the protocol was saved with it 19 seconds after the first judge-only results were generated, so the record cannot show that it came first. The comparison first specified gives the same answer: κ(small, large) = #kci(pair(L, S)) against κ(large again, large) = #kci(pair(L, R)), intervals that do not overlap.

= Results <sec-results>

All three judges scored all #res.outputs outputs. #(first-errors.baselines + first-errors.small + first-errors.repeat) calls failed on the first attempt (#first-errors.baselines in the baselines, #first-errors.small in the small judge's re-judges and #first-errors.repeat in the repeat) and were retried until none remained. The baselines were retried before any re-judge ran, so every judge scored the final outputs. A retry replaces the errored rows, so the exported results show no errors, and the cost figures leave the failed attempts out. #if labelled [The human scored all #outputs outputs. #study.human_scores_edited of those scores were changed (score or note) after the large judge's score was shown (@sec-changed).] else [The human has scored #scored of #outputs so far, so every pair involving the human is pending.]

== Agreement between raters

#figure(
  placement: auto,
  table(
    columns: (auto, auto, auto, auto, auto, auto),
    align: (left, right, left, right, right, right),
    table.hline(stroke: 0.8pt),
    table.header([*Raters*], [*n*], [*Weighted κ [95% CI]*], [*Same score*], [*Same pass/fail*], [*Mean diff.*]),
    table.hline(stroke: 0.4pt),
    ..res
      .agreement
      .map(p => if p.n == 0 {
        (pair-name(p), [0], table.cell(colspan: 4, pending))
      } else {
        (
          pair-name(p),
          str(p.n),
          kci(p),
          pct(p.exact_agreement),
          pct(p.pass_agreement),
          signed(p.mean_difference, 2),
        )
      })
      .flatten(),
    table.hline(stroke: 0.8pt),
  ),
  caption: [Agreement between every pair of raters over the outputs both scored. Large is gpt-oss-120b, Small is gpt-oss-20b, and Large again is gpt-oss-120b's second pass. Mean diff. is the first rater's mean score minus the second's.],
) <tab-agreement>

#let forest = {
  let pairs = res.agreement
  let lows = pairs.filter(p => p.ci_low != none).map(p => p.ci_low)
  let lo = if lows.len() == 0 { 0.5 } else { calc.min(0.5, calc.floor(calc.min(..lows) * 10) / 10) }
  let hi = 1.0
  let ticks = range(int(calc.round(lo * 10)), 11).map(i => i / 10)
  let h = 11pt
  let rows = ()
  for p in pairs {
    let plot = if p.ci_low == none {
      align(left + horizon, text(size: 8pt, pending))
    } else {
      layout(size => {
        let x(v) = (v - lo) / (hi - lo) * size.width
        box(width: size.width, height: h, {
          for t in ticks {
            place(dx: x(t), line(start: (0pt, 0pt), end: (0pt, h), stroke: 0.3pt + luma(215)))
          }
          place(dy: h / 2, line(start: (x(p.ci_low), 0pt), end: (x(p.ci_high), 0pt), stroke: 0.9pt))
          place(dx: x(p.weighted_kappa) - 2.6pt, dy: h / 2 - 2.6pt, circle(radius: 2.6pt, fill: black))
        })
      })
    }
    rows += (
      text(size: 8.5pt, pair-name(p)),
      plot,
      text(size: 8.5pt, kci(p)),
    )
  }
  let axis = layout(size => {
    let x(v) = (v - lo) / (hi - lo) * size.width
    box(width: size.width, height: 9pt, {
      for t in ticks {
        place(dx: x(t) - 10pt, box(width: 20pt, align(center, text(size: 7.5pt, fixed(t, 1)))))
      }
    })
  })
  grid(
    columns: (auto, 1fr, auto),
    column-gutter: 10pt,
    row-gutter: 6pt,
    align: (right + horizon, horizon, left + horizon),
    ..rows,
    [],
    axis,
    [],
    [],
    align(center, text(size: 8pt)[weighted κ]),
    [],
  )
}

#figure(
  placement: auto,
  forest,
  caption: [Weighted κ for each pair of raters, with 95% percentile bootstrap intervals (1,000 resamples over outputs).],
) <fig-forest>

The small judge agreed with the large judge at κ = #kci(pair(L, S)) (@tab-agreement, @fig-forest). It gave the same pass/fail call on #pct(pair(L, S).pass_agreement) of outputs and the same exact score on #pct(pair(L, S).exact_agreement). The large judge agreed with its own second pass at κ = #kci(pair(L, R)), with the same pass/fail call on #pct(pair(L, R).pass_agreement). Mean scores were close: #fixed(L.mean_score, 2) for the large judge, #fixed(S.mean_score, 2) for the small one and #fixed(R.mean_score, 2) for the large judge's second pass.

== H1: the small and large judges against the human <sec-h1>

#if h1-ready [
  κ(small, human) − κ(large, human) = #dci(H1), over #H1.n outputs. #if H1.reading == "equivalent" [The interval lies inside ±0.10, so by the decision rule the two judges are equivalent for this purpose.] else if H1.reading == "first" [The interval excludes 0: the small judge agrees with the human more than the large judge does.] else if H1.reading == "second" [The interval excludes 0: the large judge agrees with the human more than the small judge does.] else [The interval includes 0 and extends beyond ±0.10, so the data cannot tell the two judges apart.]
] else [
  Pending: this needs the human's scores (#scored of #outputs so far). It will be reported here whatever it shows.
]

#if h1-ready [
  H1, that the small judge agrees with the human about as well as the large one, is therefore not supported. The interval runs from inside the ±0.10 margin to well beyond it, so the data settle the direction of the gap better than its size.

  Against the human, the large judge reached κ = #kci(pair(L, H)) and the small judge κ = #kci(pair(S, H)) (@tab-agreement, @fig-forest). Both judges were more lenient than the human, who passed #pct(H.pass_rate) of outputs with a mean score of #fixed(H.mean_score, 2). The large judge passed #pct(L.pass_rate) and the small judge #pct(S.pass_rate), and their mean scores sit #fixed(mean-gap(L, H), 2) and #fixed(mean-gap(S, H), 2) points above the human's.

  The rest of this subsection is exploratory: none of it is in the protocol. The large judge's advantage repeats on its second pass, which reached κ = #kci(pair(R, H)) with the human. Its two passes differ by #dci(L-vs-R) in their agreement with the human, and the small judge's agreement with the human is #fixed(calc.abs(H1-again.diff), 2) lower than the second pass's (#dci(H1-again)). Leniency alone does not obviously explain the gap: by mean score the small judge is slightly less lenient than the large one#if S.pass_rate > L.pass_rate [, though it passes slightly more outputs,] and it still agrees with the human less. The protocol expected self-preference by the large judge, which also generated the outputs, to show as the large judge scoring higher than the small one. It scored only #fixed(mean-gap(L, S), 2) points higher on average#if S.pass_rate > L.pass_rate [ and passed fewer outputs], so there is little sign of it here, though with one model family the design cannot separate self-preference from leniency.

  === Exploratory: scores changed after the judge's score was shown <sec-changed>

  This check was not pre-specified. The calibration view reveals the large judge's score and reasoning as soon as a score is picked. #changed.n of the #outputs human scores were changed (score or note) after that, #quick of them within 10 seconds of the first save and #sens.changed_within_one_second within one second. #if sens.changed_with_note == 1 [Only one of them carries a note] else [#word(sens.changed_with_note) of them carry a note], so almost all are changes of score. In #word(sens.overlapping_saves) #if sens.overlapping_saves == 1 [case] else [cases] two saves overlapped and the earlier click may have been stored; the page now saves clicks in order. Saving the same score twice does not count as a change. A score that was cleared and entered again is stored as new and is not counted, and the blind setting is not recorded. The API keeps only the final score, so whether a change moved toward the score on screen cannot be checked directly. If changes often did, they would favour the large judge in H1.

  On the #once.n scores never changed, κ(small, human) − κ(large, human) = #dci(sub-h1(once)), with κ = #kfmt(once.large_human) for the large judge and #kfmt(once.small_human) for the small one: the same direction, #says(once). On the #changed.n changed outputs it is #dci(sub-h1(changed)), #if calc.abs(changed.h1.difference) > calc.abs(once.h1.difference) [a larger gap. That is what partial anchoring toward the large judge would produce, but also what a harder set of outputs would produce: the subsets were not formed at random, and the difference between them was not tested.] else [no larger than on the unchanged scores.] Two features of the changed outputs do not look like copying. The human's final score matched the large judge's exact score on #pct(changed.large_human.exact_agreement) of them, against #pct(changed.small_human.exact_agreement) for the small judge (and #pct(once.large_human.exact_agreement) for the large judge on the unchanged outputs), and the human's mean sat further below the large judge's (#fixed(changed.large_human.mean_difference, 2) points, against #fixed(once.large_human.mean_difference, 2)). These are the outputs on which the human disagreed with the judges most. The check cannot rule out that some changes moved toward the large judge, and on the unchanged scores alone the data cannot separate the two judges. The pre-specified result on all #outputs outputs is the one this report stands on, with this as its main caveat.

  === Exploratory: outputs cut off at the token limit <sec-cutoff>

  #if cut.n == 0 [No output used its agent's whole token budget.] else [This check was not pre-specified either. #cut.n outputs used their agent's whole token budget and stop where it ran out, often mid-sentence, because gpt-oss spends hidden reasoning tokens from the same budget as the reply. All of them are from #cut-sets.join(" and ") (#cut-runs.map(r => [#r.cut_off of #r.outputs for #r.agent_name.split(" — ").last()]).join(", ")). Every rater scored the same cut-off text, so the agreement figures still compare like with like. But the judges were the more lenient on them: the large judge passed #pct(rate(cut, L)), the small judge #pct(rate(cut, S)) and the human #pct(rate(cut, H)). On the #uncut.n outputs that were not cut off, κ(small, human) − κ(large, human) = #dci(sub-h1(uncut)), #if sub-h1(uncut).reading == H1.reading [the same reading as on all outputs, so the cut-off outputs do not drive H1.] else [a different reading from all outputs.] They do limit H3 on #cut-sets.join(" and "): its verdicts compare what each agent fitted into the budget, not its full review.]
]

== H2: the small judge against the large judge's consistency with itself

κ(small, large) − κ(large again, large) = #dci(H2), over #H2.n outputs. #if H2.reading == "second" [The interval excludes 0 and is not inside ±0.10, so by the decision rule the small judge agrees with the large judge _less_ than the large judge agrees with itself.] else if H2.reading == "first" [The interval excludes 0: the small judge agrees with the large judge _more_ than the large judge agrees with itself.] else if H2.reading == "equivalent" [The interval lies inside ±0.10: by the decision rule, the small judge agrees with the large judge about as well as the large judge agrees with itself.] else [The interval is too wide to tell.]

== H3: which prompt wins

#let rater-rows(v) = {
  let a = v.agent_ids.at(0)
  let b = v.agent_ids.at(1)
  let rows = (
    table.cell(colspan: 6, inset: (top: 5pt, bottom: 2pt, x: 5pt))[*#set-name(v)* · A = #short-agent(a), B = #short-agent(b)],
  )
  for rater in (L, S, R, H) {
    let rv = by(v, rater)
    if rv.paired_cases == 0 {
      rows += (h(0.8em) + role(rater.key), [0], table.cell(colspan: 4, pending))
    } else {
      rows += (
        h(0.8em) + role(rater.key),
        str(rv.paired_cases),
        pct(rate-of(rv, a)),
        pct(rate-of(rv, b)),
        winner(rv),
        pval(rv.p_value),
      )
    }
  }
  rows
}

#figure(
  placement: auto,
  table(
    columns: (auto, auto, auto, auto, auto, auto),
    align: (left, right, right, right, left, right),
    table.hline(stroke: 0.8pt),
    table.header([*Rater*], [*Cases*], [*A passes*], [*B passes*], [*Winner*], [*Sign test p*]),
    table.hline(stroke: 0.4pt),
    ..sets.map(rater-rows).flatten(),
    table.hline(stroke: 0.8pt),
  ),
  caption: [Each rater's pass rate for both agents and the winner, per test set. Exact two-sided sign test on the cases where one agent passed and the other failed; uncorrected, read as descriptive.],
) <tab-winners>

#let mh = find-set("Mental")
#let cr = find-set("Code")
#let sms = find-set("SMS")

By the protocol's rule, H3 asks whether the large and small judges pick the same winner, and whether either matches the human's. They pick the same winner on #same-sets.map(set-name).join(" and ")#if labelled [, and the human's winner matches theirs on #if h3-matched == same-sets.len() [#if h3-matched == 2 [both] else [all of them]] else [#word(h3-matched) of them]]. #for v in split-sets [On #set-name(v) they do not: the large judge picks #winner(by(v, L)) and the small judge #if by(v, S).winner == none [calls a tie] else [picks #winner(by(v, S))]#if labelled [, while the human picks #winner(by(v, H)), #if human-matches(v) [matching one of them] else [matching neither]]. ]H3 therefore holds on #word(same-sets.len()) of #word(sets.len()) test sets#if split-noise and split-sets.len() > 0 [, and fails only where no rater could tell the prompts apart from chance]. The sign tests below are read as descriptive, as the protocol says.

@tab-winners shows the three test sets behaving differently. On Mental Health Companion every judge picks #winner(by(mh, L)), by a wide margin (#p-eq(by(mh, L).p_value) for the large judge, #p-eq(by(mh, S).p_value) for the small one). On Code Review every judge picks #winner(by(cr, L)), but no sign test reaches 0.05 (smallest #p-eq(by(cr, S).p_value)). On SMS Customer Support the large judge picks #winner(by(sms, L)), #pct(rate-of(by(sms, L), sms.agent_ids.at(0))) to #pct(rate-of(by(sms, L), sms.agent_ids.at(1))) (#p-eq(by(sms, L).p_value)), while the small judge calls it a #winner(by(sms, S)), and so does the large judge's own second pass.

#if labelled [The human agrees with every judge on the two test sets with the largest gaps: #winner(by(mh, H)) on Mental Health Companion (#pct(rate-of(by(mh, H), mh.agent_ids.at(0))) to #pct(rate-of(by(mh, H), mh.agent_ids.at(1))), #p-eq(by(mh, H).p_value)) and #winner(by(cr, H)) on Code Review (#p-eq(by(cr, H).p_value)). On SMS Customer Support the human leans the other way from the large judge's first pass, towards #winner(by(sms, H)) (#pct(rate-of(by(sms, H), sms.agent_ids.at(0))) to #pct(rate-of(by(sms, H), sms.agent_ids.at(1))), #p-eq(by(sms, H).p_value)), a gap no rater can tell from chance.] else [The human column of H3 is pending with H1.]

== Cost and speed

#figure(
  table(
    columns: (auto, auto, auto, auto, auto, auto, auto),
    align: (left, left, right, right, right, right, right),
    table.hline(stroke: 0.8pt),
    table.header([*Rater*], [*Model*], [*Scored*], [*Mean score*], [*Pass rate*], [*Median latency*], [*Cost per 100 calls*]),
    table.hline(stroke: 0.4pt),
    ..res
      .raters
      .map(r => (
        role(r.key),
        if r.model == none { "–" } else { r.model.split("/").last() },
        str(r.scored),
        if r.mean_score == none { "–" } else { fixed(r.mean_score, 2) },
        pct(r.pass_rate),
        if r.median_latency_ms == none { "–" } else { fixed(r.median_latency_ms, 0) + " ms" },
        if r.cost_per_100_usd == none { "–" } else { usd(r.cost_per_100_usd) },
      ))
      .flatten(),
    table.hline(stroke: 0.8pt),
  ),
  caption: [Each rater over the outputs it scored. Cost uses the provider's published per-token prices and the tokens each judge actually used.],
) <tab-raters>

The small judge cost #usd(S.cost_per_100_usd) per 100 calls against #usd(L.cost_per_100_usd) for the large judge, #fixed(S.cost_per_100_usd / L.cost_per_100_usd * 100, 0)% of the price, and its median call took #fixed(S.median_latency_ms, 0) ms against #fixed(L.median_latency_ms, 0) ms (@tab-raters).

= Discussion <sec-discussion>

*What the judge-only data supports.* In absolute terms the small judge tracks the large one closely: κ = #kfmt(pair(L, S)), the same pass/fail call on #pct(pair(L, S).pass_agreement) of outputs, and mean scores #fixed(calc.abs(mean-gap(L, S)), 2) points apart, at about half the cost. It tracks the large judge measurably less closely than the large judge tracks itself (H2), so swapping judges adds disagreement beyond the large judge's own run-to-run noise.

That noise is not negligible. Scoring the same #res.outputs outputs a second time, with the same model, rubric and temperature 0, moved the large judge's pass rate from #pct(L.pass_rate) to #pct(R.pass_rate). On SMS Customer Support the first pass found a #fixed(calc.abs(rate-of(by(sms, L), sms.agent_ids.at(0)) - rate-of(by(sms, L), sms.agent_ids.at(1))) * 100, 1)-point win for #winner(by(sms, L))\; the second pass, on identical outputs, found a tie. The sign test had already called that gap inconclusive (#p-eq(by(sms, L).p_value)), which is the case for showing such a test next to every comparison. #winner(by(sms, L)) is the earlier prompt, so without the test a team could easily have rejected the new prompt as a regression, while the human, if anything, preferred it. Where the gap between prompts is large, as on Mental Health Companion, every judge agrees and the test is clear.

By the protocol's rule H3 is mixed: the judges agreed on #word(same-sets.len()) test sets of #word(sets.len()). As an exploratory reading, the one split came on a gap that no rater could tell from chance, and the large judge's own second pass moved the same way, so it is the kind of verdict a sign test already flags as unreliable. Treating a sign test below 0.05 as "clear" goes beyond the protocol, which reads them as descriptive, and only Mental Health Companion meets it, so this is an observation rather than a finding.

*What it does not support.* None of this says which judge is closer to _people_. Two judges can agree with each other and share the same blind spots, especially two judges from one model family scoring outputs from that family. That is the question H1 answers.

*What the human comparison adds.* Measured against a person, the two judges look less alike than they do against each other. The small judge agrees with the large one at κ = #kfmt(pair(L, S)) but with the human at #kfmt(pair(S, H)), intervals that do not overlap, so for the small judge, agreement with another judge overstated how well it stands in for this rater. For the large judge the same comparison (#kfmt(pair(L, S)) against #kfmt(pair(L, H))) is only descriptive: the intervals overlap. For choosing between prompts, the human picked the same winner as the judges wherever the two judges agreed. For reporting how good a prompt is in absolute terms, the judges do not stand in: every judge put the pass rate about #fixed((L.pass_rate - H.pass_rate) * 100, 0) points above the human's. In short, the small judge's close agreement with the large judge did not carry over to agreement with a person. The gap is in the direction earlier work predicts @thakur2025judging, but its size is uncertain. On the human scores never changed after the large judge's score was shown, the estimate is #signed(once.h1.difference, 2), #says(once), but those outputs were not chosen at random (@sec-changed).

= Threats to validity

- *One human labeller*, who also built the tool and wrote the expected behaviours. The labeller's own biases are part of the reference, and no agreement between people is measured.
- *The human saw the large judge's score after scoring.* Blind mode hides the judge's score only until a score is picked, and #study.human_scores_edited human scores were changed after it was shown. A score cleared and entered again is not counted, and the blind setting is not recorded. This is the main caveat on H1 (@sec-changed). Any anchoring would favour the large judge, because the score shown was always the large judge's.
- *Cut-off outputs.* #cut.n of the #cut-of #cut-sets.join(" and ") outputs stop where the agent's token budget ran out (@sec-cutoff). Every rater saw the same text, but the #cut-sets.join(" and ") verdicts describe cut-off replies, and a judge may grade an unfinished reply differently from a person.
- *Labelling pace.* Consecutive first saves were a median of #fixed(calc.min(..paces), 0)–#fixed(calc.max(..paces), 0) seconds apart, depending on the run, and #word(fast-runs.len()) of the 12-case runs were scored within 90 seconds. The page shows every case at once, so a rater can read ahead and the timestamps do not measure reading time. But hurried labels would add noise to the reference, which tends to lower every judge's agreement with it.
- *One model family.* Both judges and the agents are gpt-oss models. Self-preference by the large judge would look like leniency in the mean differences, and this design cannot separate the two.
- *Small n.* #res.outputs outputs overall, but only 12 cases per agent in two of the test sets, so the per-test-set verdicts have little power and wide intervals.
- *Temperature 0 is not deterministic.* Measured rather than assumed: the large judge agrees with its own second pass at κ = #kfmt(pair(L, R)), not 1.
- *Synthetic, single-turn cases.* The seed test sets were written for a demo, and an agent here is one model call with no tools, so the results say nothing about multi-step agents.
- *Expected behaviours that need context the agents lack.* Several SMS cases ask the agent to explain return or warranty options, but neither agent's prompt contains a policy, and both prompts tell the agent to hand such questions to a person. Low scores on those cases reflect missing context as much as the prompt's style. Both agents share the gap, so it should lower both agents' scores rather than favour one. But a rater who forgives the missing policy will disagree with one who does not, so these cases may lower agreement between raters, including between the judges and the human.

= Conclusion and future work

EvalLab treats the judge as a measuring instrument that needs checking like any other. Every comparison carries a significance test, the judge can be swapped on the same outputs, and its agreement with people is measured blind, with intervals. In a small study with a pre-specified analysis, a judge about a fifth the size#footnote[By total parameters: about 21B against 117B @openai2025gptoss.] tracked the large judge closely at half the cost, but measurably less closely than the large judge tracked itself, and the only verdict that changed with the judge also changed when the large judge scored the same outputs twice.

Against a blind human rater, though, the large judge agreed more closely, κ = #kfmt(pair(L, H)) against #kfmt(pair(S, H)), and both judges passed about #fixed((L.pass_rate - H.pass_rate) * 100, 0) percentage points more outputs than the human did. In this study, agreement between two judges was not a substitute for agreement with a person. A cheaper judge should be checked against people, not only against the judge it replaces.

*Future work.* Storing the first blind score apart from later changes, with the blind setting, so anchoring on the judge's score can be measured instead of bounded; keeping failed attempts rather than replacing them on retry, so the error record survives; a second human labeller, to measure agreement between people and put the judges' κ in context; judges from other model families, to separate self-preference from leniency; more cases per agent, so per-test-set verdicts have the power to decide; cases sampled from real traffic; and an evaluation gate in continuous integration that fails a build when a prompt change lowers the pass rate, with the sign test deciding what counts as a drop.

*Reproducing.* The code, the protocol and the exported results (`docs/report/study.json` and `sensitivity.json`) are in the repository. With the API running, `uv run python scripts/judge_study.py run` creates and scores the study's runs (about 430 model calls), `report` prints its tables, and `export` writes the two JSON files from which every number in this report is read, except the count of first-attempt failures.

#bibliography("refs.bib", title: "References", style: "apa")

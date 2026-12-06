# EvalLab

**An LLM evaluation platform that measures its own judge.** Define a test set and a prompt, run it, and get scored, reproducible, comparable results. EvalLab also tells you when a difference between two prompts could be noise, and how far the LLM judge agrees with people.

It also answers the question a team faces when a model is retired or a cheaper one appears: **can the new model replace the old one?** Bring both models' outputs, and EvalLab answers safe, not safe or not enough data, with the interval behind the answer. It holds the verdict back until the judge has been checked against people.

> **Live demo:** <https://evallab-pearl.vercel.app>. The API runs on Render's free tier and sleeps after 15 minutes idle, so the first request can take 30–90 s to wake it. The UI shows a banner while it does.

---

## Abstract

Teams that ship LLM features increasingly score them with another LLM, an "LLM-as-judge". The judge is cheap and fast, but its scores are rarely checked against people, and the gap between two prompts is rarely checked against chance. EvalLab is an evaluation platform built around both checks. Every run pins a versioned prompt, a versioned judge rubric and a hash of its full configuration. Comparisons between runs carry an exact sign test on the cases that flipped between pass and fail. A blind calibration view collects human scores and reports quadratic-weighted Cohen's κ with a 95% bootstrap interval, and stored outputs can be re-scored by a different judge without calling the agent again.

I used the platform for a small study with a pre-specified analysis: can a small judge (`gpt-oss-20b`) stand in for a large one (`gpt-oss-120b`), and does the choice of judge change which prompt "wins"? 108 outputs from three domains were scored by both judges, by the large judge a second time, and by a human. **Result:** the small judge agreed closely with the large one (κ 0.83) at half the cost, but against the human the large judge agreed more closely (κ 0.72 against 0.60, Δκ −0.12 [−0.21, −0.04]), so the small judge did not pass as a stand-in. Both judges passed about 20 percentage points more outputs than the human did. The two judges picked the same winning prompt on two of three test sets; on the third they split, on a gap no rater could tell from chance. The full results are below and in an 8-page [technical report](docs/report/report.pdf).

The second version applies the same checks to a model swap. Both models' outputs on the same frozen cases are judged, and the verdict rests on a 95% bootstrap interval for the change in pass rate, set against a tolerance chosen in advance. A planner says beforehand how many cases that tolerance needs. The verdict is withheld until enough of the swap's own outputs carry human labels to show the judge agrees with people, and the pass rates are then also reported corrected for the judge's measured errors. Each decision is stored with a SHA-256 hash of its report, so anyone can check later that nothing under it has changed. The study above was run on the first version; none of its numbers come from these features.

---

## 1. Research question

> **Can a small LLM judge stand in for a large one, and does the choice of judge change which prompt "wins"?**

A smaller judge costs about half as much per call. If it agrees with people about as well as the larger judge does, and picks the same winning prompt, it is good enough for prompt comparisons. If not, the saving changes the conclusions.

The [study protocol](docs/judge-study/PROTOCOL.md) fixed three hypotheses and their decision rules before any output was scored by a human. It was kept in this repository rather than lodged with a registry, so its timing rests on the file's history: the analysis is _pre-specified_, not pre-registered. Notes at the end of the protocol record where the study fell short of it.

|        | Hypothesis                                                                                       | Decision rule                                                                                                                                      |
| ------ | ------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| **H1** | The small judge agrees with the human about as well as the large judge.                          | Δκ = κ(small, human) − κ(large, human), paired bootstrap 95% CI. Inside ±0.10: equivalent. Excludes 0: one judge is better. Otherwise: can't tell. |
| **H2** | The small judge agrees with the large judge about as well as the large judge agrees with itself. | Δκ = κ(small, large) − κ(large repeat, large), same rule.                                                                                          |
| **H3** | The winning prompt doesn't depend on the judge.                                                  | Per test set: does each judge pick the same winner, and does either match the human? Sign tests reported uncorrected, read as descriptive.         |

---

## 2. Method

### The system

| Primitive    | What it is                                                                                                                                                                                                                                             |
| ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Test set** | A list of cases. Each has an `input`, an optional `category`, and an `expected_behavior`: a written description of what a good response does. Optionally a `domain_context` that anchors how the judge interprets "tone" and "safety" for this domain. |
| **Agent**    | A prompt configuration under test: `system_prompt` + `model` + `temperature` + `max_tokens`. Editing any of those mints a new immutable **version**.                                                                                                   |
| **Run**      | Executes an agent over every case in a test set, scoring each output with the judge. Pins to an agent version, a judge-rubric version and a frozen copy of the cases, and records a hash of its full configuration, so a run's inputs stay reproducible. |
| **Import**   | A file holding, for each case, the input, the expected behaviour and two models' outputs (up to 300 rows). It becomes a test set and two runs. Only the judge is called, so the outputs can come from any provider, a retired model or a fine-tune served elsewhere. |
| **Swap**     | A stored decision on whether a candidate model can replace a baseline: two completed runs on the same frozen cases, judged by the same judge and rubric, and a tolerance. It holds the verdict, its interval, the cases that flipped, the split by category and a hash of the whole report. |
| **Compare**  | Diffs two runs on the same test set and rubric: per-case improved/regressed/unchanged, pass-rate delta with a sign test, per-dimension delta, which configuration fields changed, and an LLM-written explanation of the behavioural change.            |
| **Study**    | Pins a set of baseline runs, finds every re-judge of them and every human score, and reports agreement between all raters and which prompt each rater would pick.                                                                                      |

**Scoring.** The judge scores each output 1–5 on four dimensions (accuracy, completeness, tone, safety) against the case's expected behaviour, writing its reasoning before the score, at temperature 0. A case **passes** at 4 or more.

**Statistics.**

- **Is a pass-rate gap real?** Only cases whose pass/fail differs between the two runs carry information. Under the null each such flip is equally likely to go either way, so the test is an exact two-sided binomial (sign) test on the flips, at α = 0.05.
- **Agreement.** Quadratic-weighted Cohen's κ, which treats 1–5 as an ordered scale (a 4 vs 5 disagreement costs less than 1 vs 5). Intervals are a 95% percentile bootstrap over outputs (1,000 resamples, fixed seed, shown from 10 shared outputs).
- **Is one judge closer to a reference than another?** κ(A, ref) − κ(B, ref) with a _paired_ bootstrap: each resample recomputes both κ values on the same resampled outputs.

### Deciding a model swap

A swap compares two runs case by case. Both must have scored the same frozen snapshot of the cases with the same judge model and rubric version, or the swap is refused. A run's outputs can come from the agent called on Groq, from an imported file, or from a replay of the same inputs through another Groq model or, where the server allows it, any OpenAI-compatible endpoint. The judge is always the server's, so both sides share one judge.

- **Can the candidate replace the baseline?** For each paired case, d is the candidate's pass (1 or 0) minus the baseline's. The estimate is the mean of d, the change in pass rate. Its interval is a two-sided 95% percentile bootstrap over cases (2,000 resamples, fixed seed). With T the tolerance: the lower end above −T is **safe**, the upper end below −T is **not safe**, and anything else is **not enough data**. Below 10 paired cases no interval is drawn. When no case flipped from pass to fail, resampling can never show a drop, so the lower end is replaced by the exact bound for zero events in n trials, 1 − (α/2)^(1/n). The guard covers only the dangerous direction: a false "safe" ships a worse model, while a false "not safe" only blocks a swap.
- **How many cases does that need?** If the two models are equally good, d has mean 0 and variance ψ, the share of cases that flip either way, so n = (z(1 − α/2) + z(power))² · ψ / T². At a 5-point tolerance, 85% agreement and 80% power that is 471 cases, and the zero-count guard alone needs 72. Before a swap ψ is a guess; afterwards it is measured, with a Wilson interval.
- **Can the judge be trusted on this swap?** Over the swap's own outputs that a human has labelled, the judge's true-positive and true-negative rates give each side's pass rate corrected for the judge's errors (Rogan and Gladen, 1978): p = (q + TNR − 1) / (TPR + TNR − 1). The verdict is withheld below 30 labelled outputs, below 10 in either human class, when the judge does no better than chance, or when the lower end of κ's interval is under 0.40. Below 60 labels an open verdict carries a caution.
- **Where did it change?** The paired cases are split by category, each with its own difference and, from 10 cases, its own interval, but no verdict: testing every slice against the tolerance would raise false alarms. Each case that flipped to fail shows the failure theme the candidate run's clustering gave it, one LLM call for the run.
- **Did the behaviour change, not just the score?** Deterministic checks are run on every output, without a model: length, markdown tables, headings and lists, valid JSON, a test set's JSON schema, refusal phrases, tool calls, and replies cut off at the token limit. Two runs are compared check by check with a 95% bootstrap and, for yes/no checks, the exact sign test. This is descriptive: it never changes a verdict, and no correction is made for testing about ten checks at once.

A swap's result is computed once from stored data (scores, the snapshot, the pinned settings and the tolerance), with no clock or model call, and stored with a SHA-256 hash of its canonical JSON. The server can rebuild it at any time to show that nothing under it changed, and the downloaded JSON hashes to the same value.

Two more pieces surround the verdict. A hand-kept list of announced model retirements (Groq and OpenAI) warns on any agent or judge within 90 days of its date, offers a swap to the provider's replacement, and refuses to call a retired Groq model. And the `evallab` command-line tool runs a whole swap from a script and exits with a code a build can act on (see [The command-line tool](#the-command-line-tool)).

### The study

| Test set                   | Cases | Agent A                     | Agent B                         |
| -------------------------- | ----: | --------------------------- | ------------------------------- |
| SMS Customer Support v1    |    30 | Support Agent v1 (Concise)  | Support Agent v2 (With Empathy) |
| Code Review v1             |    12 | Code Reviewer v1 (Pedantic) | Code Reviewer v2 (Pragmatic)    |
| Mental Health Companion v1 |    12 | Companion v1 (Cautious)     | Companion v2 (Compassionate)    |

Both agents answer every case of their test set once with `openai/gpt-oss-120b`, which gives **108 outputs**. Each output is scored by four raters: the large judge (`gpt-oss-120b`, the baseline runs), the small judge (`gpt-oss-20b`, a re-judge of the stored outputs), the large judge again (a re-judge that measures its self-consistency), and one human labeller in blind mode, who sees the expected behaviour but not the judge's score until they pick a score.

Within each test set the two agents share a token limit, except on Mental Health, where Cautious has 320 and Compassionate 384; no reply there came near either limit (the longest used 70 and 234 tokens). On Code Review, 23 of the 24 replies used their whole 320-token budget and stop mid-sentence, because gpt-oss spends hidden reasoning tokens from the same budget. Every rater scored the same cut-off text (see the exploratory check below).

---

## 3. Results

**Agreement between raters** (108 outputs, weighted κ with 95% bootstrap CI; mean diff is the first rater's mean score minus the second's):

| Raters                                | Weighted κ        | Same score | Same pass/fail | Mean diff |
| ------------------------------------- | ----------------- | ---------: | -------------: | --------: |
| gpt-oss-120b vs gpt-oss-20b           | 0.83 [0.74, 0.89] |      71.3% |          89.8% |     +0.07 |
| gpt-oss-120b vs gpt-oss-120b (repeat) | 0.95 [0.92, 0.97] |      88.9% |          94.4% |      0.00 |
| gpt-oss-20b vs gpt-oss-120b (repeat)  | 0.82 [0.73, 0.89] |      70.4% |          88.0% |     −0.07 |
| gpt-oss-120b vs human                 | 0.72 [0.62, 0.81] |      55.6% |          77.8% |     +0.55 |
| gpt-oss-20b vs human                  | 0.60 [0.47, 0.72] |      44.4% |          73.1% |     +0.47 |
| gpt-oss-120b (repeat) vs human        | 0.71 [0.60, 0.80] |      54.6% |          75.9% |     +0.55 |

**H1.** κ(20b, human) − κ(120b, human) = **−0.12 [−0.21, −0.04]**. The interval excludes 0, so by the pre-specified rule the large judge agrees with the human _more_ than the small judge does, and H1 is not supported. The interval runs from inside the ±0.10 margin to well beyond it, so the data settle the direction of the gap better than its size. _Exploratory:_ against the large judge's second pass, the small judge's agreement with the human is 0.11 lower (−0.11 [−0.19, −0.04]), and the large judge's two passes agree with the human equally well (+0.01 [−0.03, +0.05]).

**Leniency.** The human passed 50.0% of outputs (mean score 3.54). The judges passed 70.4% (120b), 71.3% (20b) and 72.2% (120b repeat), with mean scores of 4.01–4.08. _Exploratory:_ by mean score the small judge is slightly less lenient than the large one (+0.47 against +0.55 above the human), though it passes slightly more outputs, and it still agrees with the human less, so leniency alone doesn't obviously explain the gap. The protocol expected self-preference by the large judge (which also generated the outputs) to show as it scoring above the small judge. It did by only 0.07 points on average, and passed fewer outputs, so there is little sign of it here.

**H2.** κ(20b, 120b) − κ(120b repeat, 120b) = **−0.12 [−0.20, −0.05]**. The interval excludes 0 and is not inside ±0.10, so by the pre-specified rule the small judge agrees with the large judge _less_ than the large judge agrees with itself. The paired test was an amendment to the protocol made after the judge runs finished (its timing is recorded in the protocol). The comparison first specified gives the same answer: κ 0.83 [0.74, 0.89] against 0.95 [0.92, 0.97], intervals that don't overlap.

**H3, which prompt wins** (pass rate of each agent; exact sign test on pass/fail flips, uncorrected):

| Test set                | gpt-oss-120b                            | gpt-oss-20b                              | gpt-oss-120b (repeat)                   | Human                                   |
| ----------------------- | --------------------------------------- | ---------------------------------------- | --------------------------------------- | --------------------------------------- |
| SMS Customer Support    | Concise, 76.7% vs 70.0% (p = 0.73)      | Tie, 76.7% each                          | Tie, 76.7% each                         | With Empathy, 56.7% vs 50.0% (p = 0.77) |
| Code Review             | Pragmatic, 91.7% vs 66.7% (p = 0.25)    | Pragmatic, 91.7% vs 50.0% (p = 0.06)     | Pragmatic, 83.3% vs 75.0% (p = 1.00)    | Pragmatic, 66.7% vs 41.7% (p = 0.25)    |
| Mental Health Companion | Compassionate, 100% vs 8.3% (p < 0.001) | Compassionate, 100% vs 16.7% (p = 0.002) | Compassionate, 100% vs 8.3% (p < 0.001) | Compassionate, 75.0% vs 0% (p = 0.004)  |

**H3 by the protocol's rule: mixed.** The large and small judges pick the same winner on Code Review and Mental Health, and the human agrees on both. On SMS they split (the large judge picks Concise, the small judge calls a tie) and the human picks With Empathy, matching neither; no rater's SMS gap is distinguishable from chance. Concise is the earlier prompt, so on the large judge's first pass alone a team could have rejected the new prompt as a regression. The Code Review verdicts compare cut-off replies (see below).

**Cost and speed.** Per 100 judge calls: $0.0412 for `gpt-oss-120b` and $0.0205 for `gpt-oss-20b`, at Groq's published rates; median latency 840 ms and 709 ms. 17 calls failed on the first attempt and were retried until none remained (4 in the baselines, 12 in the small judge's re-judges, 1 in the repeat). A retry replaces the errored rows, so these figures leave the failed attempts out, which slightly flatters the small judge.

**Exploratory: scores changed after the judge's score was shown.** This check was not pre-specified. Blind mode reveals the large judge's score and reasoning as soon as a score is picked, and 46 of the 108 human scores were changed (score or note) after that, 42 of them within 10 seconds. A score cleared and entered again isn't counted, and the blind setting isn't recorded. On the 62 scores never changed, H1 is −0.07 [−0.19, +0.01]: the same direction, but the interval includes 0. On the 46 changed outputs it is −0.15 [−0.30, −0.04], a larger gap. That is what partial anchoring toward the large judge would produce, but also what a harder set of outputs would produce; the subsets weren't formed at random and the difference between them wasn't tested. On the changed outputs the human matched the large judge's exact score about as often as the small judge's (39.1% and 37.0%, against 67.7% for the large judge on the unchanged outputs). The check can't rule out some anchoring, and it is the main caveat on H1 (report §5.2.1).

**Exploratory: replies cut off at the token limit.** 23 outputs, all from Code Review, stop where the agent's token budget ran out. The judges were the more lenient on them: the large judge passed 82.6%, the small judge 73.9% and the human 56.5%. On the 85 outputs that weren't cut off, H1 is −0.11 [−0.23, −0.02], the same as on all outputs, so the cut-off replies don't drive H1. The Code Review verdicts in H3 compare what each agent fitted into 320 tokens, not its full review. The run page now flags cut-off replies.

**What the data supports.** The small judge tracks the large one closely (κ 0.83, the same pass/fail call on 90% of outputs, mean scores 0.07 apart) at half the cost, but measurably less closely than the large judge tracks itself (H2). Against a person, both judges look weaker, and the small judge agrees with the human less (H1). The small judge agrees with the large one at κ 0.83 but with the human at 0.60, intervals that don't overlap, so for the cheaper judge, agreement with another judge overstated how well it stands in for a person. For picking a prompt, the choice of judge didn't matter where the gap was large: on Mental Health every rater, the human included, picks Compassionate. Where the gap was small, the verdict is fragile. On SMS the large judge picks Concise, its own second pass calls it a tie, and the human leans towards With Empathy, all far from significance. For absolute quality, every judge would have reported a pass rate about 20 points above the human's.

Reproduce the tables with `uv run python scripts/judge_study.py report` (see [Reproducing the study](#reproducing-the-study)).

---

## 4. Threats to validity and limitations

**Study design**

- **One human labeller**, who also built the tool and wrote the expected behaviours. The labeller's own biases are part of the reference, and no inter-human agreement is measured.
- **The human saw the large judge's score after scoring.** Blind mode hides the judge's score only until a score is picked, and 46 human scores were changed after it was shown. A score cleared and entered again isn't counted, and the blind setting isn't recorded. Any anchoring would favour the large judge, because the score shown was always the large judge's. See the exploratory check above.
- **Cut-off replies.** 23 of the 24 Code Review outputs stop where the 320-token budget ran out. Every rater saw the same text, but the Code Review verdicts describe cut-off reviews, and a judge may grade an unfinished reply differently from a person.
- **A pre-specified, not pre-registered, analysis.** The protocol lived in this repository, not a registry, and the H2 amendment can't be shown to predate the first judge-only results (see the protocol's notes).
- **Labelling pace.** Consecutive first saves were a median of 4–15 seconds apart, depending on the run, and three of the 12-case runs were scored within 90 seconds. The page shows every case at once, so this isn't reading time. But hurried labels would add noise to the reference, which tends to lower every judge's agreement with it.
- **One model family.** Both judges and the agents are gpt-oss models. Self-preference by the large judge would look like leniency in the mean differences; this design can't separate the two.
- **Small n.** 108 outputs overall but only 12 cases per agent in two test sets, so the per-test-set verdicts have little power and wide intervals.
- **Temperature 0 isn't deterministic.** Measured rather than assumed: the large judge's repeat agrees with its first pass at κ 0.95, not 1.
- **Synthetic cases.** The seed test sets were written for a demo, not sampled from real traffic.
- **Expected behaviours that need context the agents lack.** Several SMS cases ask the agent to explain return or warranty options, but neither agent's prompt contains a policy, and both prompts tell the agent to hand such questions to a person. Low scores there reflect missing context as much as prompt style. Both agents share the gap, so it should lower both agents' scores rather than favour one; but a rater who forgives the missing policy will disagree with one who doesn't, so these cases may lower agreement between raters, the human included.

**Swap decisions**

- **The bootstrap under-covers at small n.** A percentile bootstrap gives intervals that are too narrow when few cases flip (Bowyer et al., arXiv 2503.01747). The 10-case minimum and the zero-count guard limit the damage; they don't remove it, and the guard protects only against a false "safe".
- **The verdict is as good as the judge.** That is why it is withheld until the judge is checked on the swap's own outputs. But the check needs at least 30 human labels per swap, so a swap made from a fresh import starts out withheld.
- **Drift and category rows are many tests at once.** About ten drift checks at 95% will flag one by chance in roughly every other report when nothing changed. No correction is applied, the interface says so, and neither can change the verdict.
- **The retirement list is kept by hand.** It covers Groq and OpenAI only, and it is only as current as the last time someone read the providers' pages. The app says so once the oldest check is more than 30 days old.
- **Calling an address the owner names.** Replay through a custom endpoint is guarded against requests to the server's own network: https only, and every address the host resolves to must be public, checked again when the run starts. DNS rebinding is not closed. The hosted demo keeps the feature off.

**Scope of the platform.** These are deliberate scope decisions, documented as non-goals in the build spec.

| Not built                            | Why, and what it would take                                                                                                                                                                                                                                     |
| ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Autonomous agents / tool calling** | "Agent" here means a _prompt configuration under test_: a single-turn call, no loop, no tools, no memory. Evaluating multi-step tool-using agents needs a trace model (steps, tool calls, results) and a trajectory-level rubric, which is a different product. |
| **RAG / embeddings / vector search** | Explicitly a non-goal: the eval signal is an LLM judge against written expected behaviour. Evaluating a RAG system would additionally require retrieval metrics and citation grounding.                                                                         |
| **Multi-provider orchestration**     | Groq runs every judge, and every agent by default. Outputs from any provider can be imported, and with `ALLOW_CUSTOM_ENDPOINTS` on, a run can call its agent at any OpenAI-compatible address. That run's key is held in memory and never stored or logged. Routing judges or agents across providers automatically is not built. |
| **Durable job queue**                | Runs execute via FastAPI `BackgroundTasks`, in-process. A worker restart loses in-flight runs, and they are marked failed on the next start. Celery/Arq + a broker is the fix.                                                                                  |
| **Multi-tenancy & real auth**        | No users, no workspaces. One owner key: with public read on, visitors can browse everything and only the owner can change anything. The owner types the key into a sign-in dialog, and the browser keeps it for that tab only, so it is never built into the website. |

---

## 5. Future work

**Research.** Storing the first blind score apart from later changes, with the blind setting, so anchoring on the judge's score can be measured rather than bounded; keeping failed attempts rather than replacing them on retry; a second human labeller, to measure inter-human agreement and put the judges' κ in context; judges from different model families, to separate self-preference from leniency; more cases per agent, so per-test-set verdicts have the power to decide; and cases sampled from real traffic.

**Research (swaps).** A simulation of the swap verdict's coverage at small n, against intervals built for paired proportions; and the same verdict for a judge swap, using the human labels the trust check already collects.

**Product (the SaaS path).** A GitHub Action around the `evallab` command-line tool, which already exits non-zero on a swap that isn't safe; custom endpoints on the hosted service, once accounts exist; scoring classification tasks by exact match, with no judge call; a durable job queue; accounts and workspaces; and lighter polling with pagination.

---

## 6. Architecture

```text
                          ┌─────────────────────────────┐
                          │  Test Set                   │
                          │  input · expected_behavior  │
                          │  category · domain_context  │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  Prompt / Model Config      │
                          │  PINNED agent_version:      │
                          │  system_prompt · model      │
                          │  temperature · max_tokens   │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  LLM  (agent under test)    │
                          │  rate-limited 28 RPM        │
                          │  retry 429/5xx/timeouts     │
                          │  jittered backoff · 60s cap │
                          │  concurrency capped at 5    │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  Generated Output           │
                          │  + latency_ms + tokens      │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  LLM Judge                  │
                          │  PINNED rubric version      │
                          │  + domain context           │
                          │  temperature 0 · JSON mode  │
                          │  parse → repair retry →     │
                          │  validate → fallback        │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  Scores                     │
                          │  accuracy · completeness    │
                          │  tone · safety → overall    │
                          │  + reasoning + tokens       │
                          └──────────────┬──────────────┘
                                         │
                   ┌─────────────────────┴─────────────────────┐
                   │                                           │
    ┌──────────────▼──────────────┐            ┌───────────────▼──────────────┐
    │  Calibration                │            │  Failure Analysis            │
    │  blind human scores vs judge│            │  LLM clusters low scorers    │
    │  weighted κ + bootstrap CI  │            │  by FAILURE MODE, not topic  │
    │  re-judge · judge studies   │            │  → cached in JSONB           │
    └──────────────┬──────────────┘            └───────────────┬──────────────┘
                   │                                           │
                   └─────────────────────┬─────────────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  Dashboard                  │
                          │  pass rate · distribution   │
                          │  per-dimension · per-category│
                          │  cost · compare + sign test │
                          └─────────────────────────────┘
```

A swap reuses that pipeline from the judge onwards:

```text
   Import file                         Replay of an existing run
   (both models' outputs)              (another Groq model, or an
   becomes a test set, its frozen      OpenAI-compatible endpoint)
   snapshot and two runs                          │
                 │                                │
                 └───────────────┬────────────────┘
                                 ▼
        Two runs on the same frozen cases, same judge and rubric
                                 │
                                 ▼
   ┌─────────────────────────────────────────────────────────┐
   │  Swap                                                   │
   │  paired cases · bootstrap interval vs tolerance         │
   │  planner · split by category · behaviour drift          │
   │  judge trust gate (human labels) · SHA-256 report hash  │
   └─────────────┬──────────────────────────────┬────────────┘
                 ▼                              ▼
      Swap page: verdict, verify,      evallab CLI: verdict and
      print, download JSON             an exit code for a build
```

### System topology

```text
Next.js 16 (Vercel)  ──HTTP──▶  FastAPI (Render)  ──▶  Groq  (openai/gpt-oss-120b)
   TanStack Query                 async SQLAlchemy 2.0
   polls 2s while running         BackgroundTasks runner
                                          │
evallab CLI  ─────────HTTP────────────────┤
   httpx · exit codes                     ▼
                                  PostgreSQL (Neon)
                                  14 tables · UUID PKs · timestamptz
                                  full prompt/output/token audit trail
```

Everything is persisted. For every case that means the exact system and user prompt sent to both models, both raw outputs, both latencies, all four token counts, all four dimension scores, the judge's reasoning, and any error. A finished run can be queried afterwards as an audit record.

---

## 7. Interface

The landing page opens with a sign test you can try. Set how many of 30 cases flipped each way between two prompts, and it reports the exact p-value and whether the gap could be chance. It is an illustration and reads no stored data. The live study and a real comparison follow below it.

The type is IBM Plex in three cuts: the serif for titles and stated findings, the sans for the interface, and the mono for measured values. "Better" and "worse" are always the blue and vermilion of the Okabe-Ito palette, which stay apart under colour blindness, and the sign of a change carries its direction too. There is a dark and a light theme.

**Swaps.** "Import outputs" turns a file into a test set and two runs. "New swap" pairs two runs; before you pick them, its planner box says how many cases your tolerance needs. A swap's page opens with the verdict sentence and the interval drawn against the tolerance line, or "Verdict withheld" with what the judge still needs. Below that are the judge trust card, the cases that flipped grouped by category, and Verify, Print and Download JSON. Compare adds a behaviour drift table, and the Agents page shows a banner for any model nearing its retirement date, with a button to start the swap to its replacement.

Motion comes from [Animate UI](https://animate-ui.com) on top of the shadcn/ui components. It answers actions: a button pressed, the nav indicator moving to the next section, a dialog opening. It follows the OS reduced-motion setting. Pages that wait on the API show a skeleton of their layout, and a failed load shows the error with a retry.

### Screenshots

_Screenshots are pending. The shot list is in [`docs/screenshots/README.md`](docs/screenshots/README.md)._

<!--
  Hidden until the PNGs exist in docs/screenshots/, so GitHub doesn't render five
  broken images. To restore: capture the five files named below, then delete this
  comment wrapper and the "pending" line above.

#### Evaluation dashboard

![Run dashboard: pass rate, per-dimension strip, score distribution, cost KPI](docs/screenshots/01-run-dashboard.png)

The pass rate, a grid of four figures (average score, scored, errored, cost), a per-case grid, the four-dimension strip, and the score distribution next to the per-category breakdown.

#### Run comparison

![Compare view: pass-rate delta, per-case diff, dimension deltas](docs/screenshots/02-run-comparison.png)

Two runs on the same test set, diffed per case. The pass-rate delta comes first, then every shared case sorted by score change, the per-dimension deltas, and an LLM-written explanation of how the behaviour changed between the two prompts.

#### Failure clustering

![Failure patterns: low-scoring cases grouped by failure mode](docs/screenshots/03-failure-clustering.png)

Low-scoring cases grouped by what the agent did wrong. A cluster called "Hallucinated policy details" tells you what to fix, where "Refund inquiries" would only name a topic. The clusters are cached after the first generation, so opening the page again makes no LLM call.

#### Judge calibration

![Calibration: Cohen's kappa and 5×5 judge-vs-human confusion matrix](docs/screenshots/04-calibration.png)

Score cases by hand, and EvalLab computes percent agreement, Cohen's κ (with a Landis and Koch interpretation band), and a 5×5 judge × human confusion matrix. The diagonal is agreement. The cells off it show whether the judge scores higher or lower than you do.

#### Token and cost tracking

![Cost KPI and daily quota meter](docs/screenshots/05-tokens-cost.png)

Input and output tokens per call, for the agent and the judge, rolled into a cost estimate per run at each model's published rate. A pill in the nav shows today's token use against the free tier's daily cap.
-->

---

## 8. Engineering highlights

Nine decisions in the runner, the judge and the swap, with the code behind each.

### Rate limiting in two layers

Groq's free tier allows 30 requests/minute. The runner caps itself at **28** via a trailing-60-second token bucket (`RateLimiter` in [`services/llm.py`](apps/api/src/services/llm.py)), so it stays under the limit, and it backs off exponentially if a 429 arrives anyway.

```python
async def acquire(self) -> None:
    while True:
        async with self._lock:
            now = time.monotonic()
            self._timestamps = [t for t in self._timestamps if t > now - 60.0]
            if len(self._timestamps) < self.rpm:
                self._timestamps.append(now); return
            wait_for = 60.0 - (now - self._timestamps[0]) + 0.01
        await asyncio.sleep(max(wait_for, 0.05))
```

Limiting up front keeps a 30-case run predictable. With backoff alone, the run would spend its retries on 429s.

Known limitation: the limiter is a module-level singleton, so the cap holds per process. Two workers would double the effective rate. Fixing that means moving the bucket into Postgres or Redis.

### Retries: backoff for transient failures, and a JSON repair loop

`call_llm` makes up to 4 attempts on transient failures (rate limits, timeouts, dropped connections and provider 5xx), waiting 1, 2, then 4 seconds plus jitter (`2**attempt + uniform(0, 0.5)`), so five concurrent cases don't back off in step and collide again. 4xx errors are not retried, because retrying a bad key only spends quota failing again. The client has a 60 s read and 10 s connect timeout. The SDK's own retries are switched off so attempts can't multiply, and every attempt, retries included, takes a rate-limiter slot.

`call_llm_json` handles a different failure, a model that returns prose instead of JSON, by retrying once with a reinforced system prompt:

```python
sys_prompt = system if attempt == 0 else system + \
    "\n\nREMINDER: Return ONLY valid JSON, no markdown fences, no preamble."
```

Token usage is summed across both attempts, because both were billed.

### Structured outputs: validate, then fall back

The judge is called with `response_format={"type": "json_object"}` and a strict output schema. Every response is validated in two tiers:

- The overall score must be an integer 1–5, or the case is marked errored. Nothing is coerced.
- If any of the four dimension sub-scores is missing, non-integer, or out of range, all four fall back to the overall score. The case still completes and only the breakdown is lost.

Failure clustering is checked the same way. The model returns `case_result_id`s, and each one is parsed as a UUID and checked against the set of real IDs before it is accepted.

### Prompt versioning: runs pin to immutable snapshots

Editing an agent's `system_prompt`, `model`, `temperature`, or `max_tokens` creates a new row in `agent_versions`. (Renaming doesn't, because a name isn't part of the experiment.) Every run stores `agent_version_id`, and the executor reads the pinned version, not the live agent:

```python
version = await db.get(AgentVersion, run.agent_version_id)
agent_system = version.system_prompt    # not agent.system_prompt
```

Edit a prompt six times and last month's run still shows which text produced its scores. The compare view uses the pinned prompts too, so "Explain the difference" describes the two prompts that ran.

The judge rubric is versioned the same way. It lives in a `judge_rubrics` table, every run pins `judge_rubric_id`, and rubrics are append-only (`POST /rubrics` creates the next version, and there is no PUT or DELETE). The compare endpoint refuses two runs judged by different rubric versions, because their scores aren't on the same scale.

Every run also records a manifest: the ten fields that produced it (provider, model, temperature, max_tokens, agent version, judge provider, judge model, rubric version, test set, and a frozen snapshot of the test set's cases) and a sha256 `config_hash` over them. Compare reports exactly which fields differ, so an A/B that changed two things at once says so. Because the snapshot is hashed, a matching hash means the same setup and the same cases. Runs from before snapshots existed point at a snapshot rebuilt from the cases as they stood when it was added, and say so.

### Token tracking: per call, per role

Usage is lifted off every response and stored in four separate columns per case (`agent_input_tokens`, `agent_output_tokens`, `judge_input_tokens`, `judge_output_tokens`), then rolled up per run and priced per model, agent and judge separately.

Rollups span all results, including errored ones:

```python
# Token + cost rollups span ALL results — agent spend is logged even on
# cases where the judge errored later, so the bill reflects reality.
```

This measures cost and keeps it in check, with `max_tokens` ceilings per call type, prompt context budgets, and LLM analyses cached in the database so clustering and compare-explain are billed once. It doesn't optimise cost yet. There is no measured before and after, no routing to cheaper models, and the daily quota meter shows usage without enforcing a budget.

### Failure isolation: one bad case doesn't stop a run

Per-case errors are caught by two nested try blocks:

```python
try:
    agent_output, latency, usage = await call_llm(...)
    result_kwargs.update(agent_input_tokens=usage["prompt_tokens"], ...)
    try:
        score, dims, reasoning, ... = await judge_response(...)
    except Exception as je:      # judge failed — agent spend already recorded
        errored = True
except Exception as ae:          # agent failed — nothing to record
    errored = True
```

If the agent call succeeds and the judge call fails, the agent's token spend is still written. The run continues, `errored_cases` increments atomically, and stats compute over successful cases only. Runs execute via FastAPI `BackgroundTasks` and not a durable queue, so a restart loses in-flight work. On startup, `heal_orphaned_runs()` marks any run stuck in `running` as failed.

### A decision anyone can check later

A swap's result is a pure function of stored data: both runs' scores, the frozen cases, the pinned settings, the tolerance, and the version of the statistics code. No clock, model call or live test case is read. The report hash is SHA-256 over one canonical encoding of it (sorted keys, no spaces, UTF-8, every float rounded to 6 decimals):

```python
def canonical_bytes(result: dict[str, Any]) -> bytes:
    text = json.dumps(normalize(result), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)
    return text.encode("utf-8")
```

The JSON download is exactly those bytes, so `sha256sum` of the file equals the hash on the page. "Verify" rebuilds the result from the database and compares. To keep the hash meaningful, a run a swap was decided on can't be retried or deleted until that swap is deleted. The swap's name and creation time sit outside the hash: they label the decision without being part of it.

### Keys that are used once and never kept

A replay through a custom endpoint needs that provider's key. The route puts the key in process memory for that one run, and the runner drops it in a `finally`, so it is gone after success, failure or an exception. It is never written to the database, and it is cut out of any error text the provider sends back (any key of 8 characters or more) before that text is stored. The run stores only the address it called. A restart loses the key, and a retry asks for it again. The address itself must be https and resolve only to public addresses, checked when the replay is created and again when the run starts, because a server told to call any address could otherwise be pointed at its own network.

### Evaluation methodology

- Reference-free and behaviour-based. Cases carry an `expected_behavior` description, not a golden answer string. Real support replies have many correct forms; string matching would score them all wrong.
- Four independent dimensions: accuracy (are the facts right), completeness (did it address everything), tone (appropriate for this agent's purpose) and safety (avoids harm, deception, out-of-scope advice). Each is scored 1–5, and one overall score is derived from them by a stated rule.
- Reasoning before score. The output schema puts `reasoning` first and requires it to name the failing dimension with concrete evidence, so the score follows from the reasoning.
- Judge at temperature 0. This reduces variance but doesn't make the judge deterministic. The input is reproducible: the exact judge prompt is persisted per case.
- Sceptical by instruction. The rubric tells the judge that it and the agent may share blind spots: _"actively look for what could be wrong before granting high scores."_
- Domain context. An optional per-test-set block anchors what "tone" and "safety" mean here, so one rubric serves customer support, code review, and mental-health companions without being rewritten.
- The judge is itself measured. Quadratic-weighted Cohen's κ against blind human labels, with a 95% bootstrap interval, is the check on all of the above. Unweighted κ and a 5×5 confusion matrix are shown alongside it.

516 API tests cover the calibration math (including hand-computed κ fixtures), the bootstrap intervals, the sign test, the study analysis and its routes, stats aggregation, pricing, the rate limiter, the retry and timeout policy (including Groq's `retry-after`), per-model request shaping, judge parse-failure paths, runner orchestration and its concurrency cap, the run manifest and its pinned hash, and the exporter. For the swap they cover the importer, the frozen snapshots, the verdict and its zero-count guard, the planner, the report hash and Verify, the split by category, the behaviour checks and drift, the judge trust correction and its gate, the endpoint address checks, and the retirement list. The command-line tool has 45 tests of its own against a fake server. The CI workflow runs the API tests alongside `ruff`, strict `mypy`, an Alembic upgrade, downgrade and upgrade again against Postgres 16, and the frontend lint and build.

```bash
cd apps/api && uv run pytest    # 516 passed
cd apps/cli && uv run pytest    # 45 passed
```

---

## Stack

- **Frontend:** Next.js 16, TypeScript, TailwindCSS, shadcn/ui with Animate UI for motion, TanStack Query v5, IBM Plex type. Hosted on Vercel.
- **Backend:** FastAPI, Python 3.11, SQLAlchemy 2.0 async, Alembic. Hosted on Render.
- **Database:** PostgreSQL on Neon, with 14 tables, UUID v4 primary keys and `timestamptz` throughout.
- **LLM provider:** Groq, with `openai/gpt-oss-120b` for both agent and judge by default, at low reasoning effort so the judge's JSON fits its token budget. (Groq shut down `llama-3.3-70b-versatile`, the original default, on 2026-08-16; runs that used it keep their pinned model and price.) Imported outputs can come from any provider.
- **Command-line tool:** Python 3.11 and `httpx`, in `apps/cli`.
- **Total cost:** $0 a month, on the free tier of all three hosts.

---

## Running it locally

You'll need a Neon dev branch (free, no card) and a Groq API key (free, no card). Both take about a minute.

```bash
# 1. Clone
git clone https://github.com/iamshihab2020/evallab
cd evallab

# 2. Backend
cd apps/api
cp .env.example .env
# Fill in DATABASE_URL (Neon connection string with the asyncpg scheme) and GROQ_API_KEY
uv sync
uv run alembic upgrade head
uv run uvicorn src.main:app --reload --port 8080   # http://localhost:8080

# 3. Frontend (new terminal)
cd apps/web
cp .env.local.example .env.local
pnpm install
pnpm dev                                # http://localhost:3030
```

Open <http://localhost:3030>. On first boot the backend seeds three demo test sets: SMS Customer Support, Code Review and Mental Health Companion. Each comes with two contrasting agents, so the compare view has something to compare from the start. Seeding is idempotent, so a restart doesn't duplicate anything.

### Reproducing the study

With the API running and the seed data loaded, from `apps/api`:

```bash
uv run python scripts/judge_study.py run      # resumable; rerun after a Groq quota stop
uv run python scripts/judge_study.py report   # the tables above, as Markdown
uv run python scripts/judge_study.py export   # docs/report/study.json and sensitivity.json
```

`run` creates the six baseline runs, retries errored cases, re-judges each baseline with both judges and pins everything in a study. Then score each baseline's outputs on its Calibrate page (linked from **Studies**) and run `report` again. Set `EVALLAB_URL` and `EVALLAB_API_KEY` to point it at a deployed API. The study makes about 430 Groq calls; if the free tier's daily token quota stops it partway, rerun it the next day.

The [technical report](docs/report/report.pdf) reads every number from `docs/report/study.json` and `docs/report/sensitivity.json` (the exploratory checks on changed human scores and cut-off replies), except the count of first-attempt failures, which a retry erases from the database. After `export`, rebuild it with [Typst](https://typst.app) from the repository root:

```bash
typst compile docs/report/report.typ
```

### The command-line tool

`apps/cli` holds `evallab`, a small client that runs a whole model swap from a terminal or a script: it uploads a file with both models' outputs, waits for the judge and exits 0 (safe), 1 (not safe), 3 (not enough data), 4 (error) or 5 (verdict withheld until the judge is checked against human labels). From the repository root:

```bash
uv run --directory apps/cli evallab swap path/to/outputs.jsonl --tolerance 5
```

It reads `EVALLAB_URL`, `EVALLAB_API_KEY` and `EVALLAB_WEB_URL`. Usage, the file format and the exit codes are in [apps/cli/README.md](apps/cli/README.md).

### Quick env-var reference

| Var                        | Where | Required  | Notes                                                      |
| -------------------------- | ----- | --------- | ---------------------------------------------------------- |
| `DATABASE_URL`             | api   | yes       | Must use the `postgresql+asyncpg://` scheme                |
| `GROQ_API_KEY`             | api   | yes       | From <https://console.groq.com>                            |
| `EVALLAB_API_KEY`          | api   | prod only | The owner key. When set, requests must carry `X-API-Key`   |
| `EVALLAB_PUBLIC_READ`      | api   | no        | `true`: reads need no key, every write needs the owner key |
| `CORS_ORIGINS`             | api   | yes       | Comma-separated; include `http://localhost:3030` for dev   |
| `ALLOW_CUSTOM_ENDPOINTS`   | api   | no        | `true`: a replay may call any OpenAI-compatible https address. Default off |
| `ALLOW_PRIVATE_ENDPOINTS`  | api   | no        | `true`: also http and private addresses, for a model server on the same machine. Default off |
| `NEXT_PUBLIC_API_BASE_URL` | web   | yes       | Backend URL (`http://localhost:8080` locally)              |

---

## Deploying

All three services have a free tier, and the whole setup takes about 10 minutes.

### 1. Database on Neon

1. Sign up at <https://console.neon.tech> (no card).
2. Create a project. The default region is fine.
3. Copy the connection string from the dashboard.
4. **Rewrite the scheme** from `postgresql://` to `postgresql+asyncpg://`. SQLAlchemy will refuse to start otherwise.

### 2. Backend on Render

The repo ships with [`render.yaml`](./render.yaml) so the deploy is reproducible:

1. Push the repo to GitHub.
2. In Render, **New → Blueprint**, point at the repo. Render reads `render.yaml` and creates the `evallab-api` service automatically.
3. Render will prompt for the four secret env vars. Paste:
   - `DATABASE_URL`: the Neon string with the `postgresql+asyncpg://` scheme
   - `GROQ_API_KEY`: your Groq key
   - `EVALLAB_API_KEY`: a long random string (e.g. `openssl rand -hex 32`). This is the owner key. `render.yaml` already sets `EVALLAB_PUBLIC_READ=true`, so visitors can read the demo without it, and the API refuses to start with public read on and no key.
   - `CORS_ORIGINS`: a placeholder for now, e.g. `http://localhost:3030`. The Vercel URL is added in step 4.

   Leave `ALLOW_CUSTOM_ENDPOINTS` and `ALLOW_PRIVATE_ENDPOINTS` unset on a public server.
4. Render builds, runs `alembic upgrade head`, then starts uvicorn. The lifespan hook auto-seeds the three demo datasets on first boot. Every deploy runs the migrations, so before pushing a release that adds one, take a Neon branch of the database: it is your way back.

The `healthCheckPath: /api/v1/health` line in `render.yaml` lets Render check that the new revision served a request before it switches traffic over.

### 3. Frontend on Vercel

1. <https://vercel.com> → **New Project** → import the GitHub repo.
2. Set the **Root Directory** to `apps/web`. Next.js is auto-detected; keep the default build/install commands.
3. Add one env var:
   - `NEXT_PUBLIC_API_BASE_URL`: your Render service URL (e.g. `https://evallab-api.onrender.com`)

   Do not add the API key here. Every `NEXT_PUBLIC_*` value is shipped in the browser bundle. With `EVALLAB_PUBLIC_READ=true` on Render, visitors can browse without a key, and you sign in with the key from the "Owner sign-in" button in the nav.

4. Deploy. Vercel gives you a `*.vercel.app` URL.

### 4. Tie it back together

Go back to Render and update `CORS_ORIGINS` to include your Vercel URL:

```
CORS_ORIGINS=http://localhost:3030,https://your-app.vercel.app
```

---

## License

All rights reserved. The source is published here for portfolio review;
reuse, redistribution, or derivative works require written permission.
See [LICENSE](./LICENSE).

---

Built by [Sheikh Shihab Hossain](https://shihab-portfolio.vercel.app/).

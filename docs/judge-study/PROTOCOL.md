# Judge study v1: protocol

Written on 2026-12-02, before any study output was scored by a human. The analysis below is fixed in advance, and anything added later is marked as exploratory in the results.

## Question

**Can a small LLM judge stand in for a large one, and does the choice of judge change which prompt "wins"?**

EvalLab scores agent outputs with an LLM judge, and teams compare prompts by those scores. A smaller judge costs about half as much per call. If it agrees with people about as well as the larger judge does, and picks the same winning prompt, the cheaper judge is good enough for prompt comparisons. If it doesn't, the saving changes the conclusions.

## Design

**Materials.** The three seed test sets that ship with EvalLab, 54 cases in all:

| Test set                   | Cases | Agent A                     | Agent B                         |
| -------------------------- | ----: | --------------------------- | ------------------------------- |
| SMS Customer Support v1    |    30 | Support Agent v1 (Concise)  | Support Agent v2 (With Empathy) |
| Code Review v1             |    12 | Code Reviewer v1 (Pedantic) | Code Reviewer v2 (Pragmatic)    |
| Mental Health Companion v1 |    12 | Companion v1 (Cautious)     | Companion v2 (Compassionate)    |

Each case has an input and a written expected behaviour. Both agents answer every case of their test set once, which gives **108 outputs**.

**Agents.** Every agent answers with `openai/gpt-oss-120b` on Groq, keeping its seeded prompt, temperature (0.5–0.7) and token limit (256–384). The run manifest records each run's exact configuration and hash.

**Raters.** Each output is scored 1–5 against the case's expected behaviour by four raters:

1. **Large judge:** `openai/gpt-oss-120b`, rubric v1 (accuracy, completeness, tone, safety), temperature 0. These six runs are the baselines.
2. **Small judge:** `openai/gpt-oss-20b`, same rubric and settings, scoring the stored outputs (a re-judge, so the agent is not called again).
3. **Large judge, repeated:** `openai/gpt-oss-120b` scoring the same stored outputs a second time. This measures how far one judge agrees with itself, which sets a ceiling on how well any judge can agree with it.
4. **Human:** one labeller (the author) using the calibration view in blind mode. The judge's score is hidden until the human has scored the case, and the expected behaviour is shown.

A case **passes** at a score of 4 or more, the same threshold the app uses everywhere.

**Procedure.** `apps/api/scripts/judge_study.py run` creates the six baseline runs, retries any errored cases, re-judges each baseline with both judges, and pins the baselines in a study record. The human then scores all 108 outputs. `judge_study.py report` prints the results.

## Measures

For every pair of raters, over the outputs both scored:

- **Quadratic-weighted Cohen's κ** (the primary measure), with a 95% percentile bootstrap interval: 1,000 resamples of outputs, fixed seed 0.
- Exact agreement, pass/fail agreement, and the mean score difference.

For every rater: the number of outputs scored, the mean score, the pass rate, and for judges the median call latency and the estimated cost of 100 calls at Groq's published per-token rates.

For every test set and rater: each agent's pass rate over the cases that rater scored for both agents, the winner (the higher pass rate, or a tie), and an exact two-sided sign test on the cases where one agent passed and the other failed.

## Decision rules (fixed in advance)

- **H1. The small judge agrees with the human about as well as the large judge.** The primary comparison is κ(small, human) − κ(large, human), with a 95% paired bootstrap interval that resamples outputs. If the interval lies inside ±0.10, the judges are called equivalent for this purpose. If it excludes 0, one judge is better. Otherwise the data can't tell them apart.
- **H2. The small judge agrees with the large judge about as well as the large judge agrees with itself.** Compare κ(small, large) with κ(large, large repeat), descriptively, with both intervals. _Added the same day, after the runs finished but before any result was looked at:_ the same paired bootstrap as H1 is also reported here, as κ(small, large) − κ(large repeat, large), read with the same ±0.10 rule.
- **H3. The winning prompt doesn't depend on the judge.** For each test set, check whether the large and small judges pick the same winner, and whether either matches the human's winner. Each sign test is reported as is, with no correction for three test sets, and read as descriptive.

A null or mixed result will be reported as it comes out.

## Threats to validity

- **One human labeller.** The "human" rater is a single person, so their own biases are part of the reference. No inter-human agreement is measured.
- **One model family.** Both judges are gpt-oss models, and the agents use gpt-oss-120b too. The large judge may favour outputs from its own model (self-preference). That would show up as the large judge scoring higher than the small judge and the human. The mean differences make this visible, but this design can't separate it from plain leniency.
- **Small n.** 108 outputs overall, but only 12 cases per agent in two of the test sets. The per-test-set verdicts have little power, and the intervals will be wide.
- **Temperature 0 isn't fully deterministic.** The repeated large-judge run measures exactly this, and its agreement is reported rather than assumed to be 1.
- **The labeller built the tool and wrote the expected behaviours.** Blind mode hides the judge's score until a case is scored, and scores changed after that are counted and reported, but the labeller still knows the rubric and the domain.
- **Seed data is synthetic.** The cases were written for a demo, not sampled from real traffic.

## Notes added after the study (2026-12-03)

These leave the plan above as it was written. They record where the record falls short of it.

- **Registration.** This protocol was kept in the repository, not lodged with a registry, so "fixed in advance" rests on the file's own history rather than an independent timestamp. The write-up therefore calls the analysis _pre-specified_, not pre-registered.
- **Timing of the H2 amendment.** The paired test was coded before the judge runs finished, but this file was last saved 19 seconds after the first judge-only results were generated, so its history cannot show that the amendment came before any result existed. The descriptive comparison first specified gives the same answer.
- **Blind mode.** The calibration view reveals the judge's score and reasoning as soon as a score is picked. The blind setting is a toggle and is not recorded, and a score that is cleared and entered again is stored as new, so it is not counted as a change.
- **Errored calls.** 17 judge or agent calls failed on the first attempt (4 in the baselines, 12 in the small judge's re-judges, 1 in the repeat) and were retried until none remained. A retry replaces the errored rows, so the exported results show none.
- **Cut-off outputs.** 23 of the 24 Code Review outputs used their whole 320-token budget and stop mid-sentence (gpt-oss spends hidden reasoning tokens from the same budget). Every rater scored the same cut-off text.

## Reproduce

From `apps/api`, with the API running and the seed data loaded:

```bash
uv run python scripts/judge_study.py run      # resumable; rerun after a Groq quota stop
uv run python scripts/judge_study.py report   # Markdown tables on stdout
```

Then score each baseline run's outputs on its Calibrate page (linked from the study page), and run `report` again.

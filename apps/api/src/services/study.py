"""Judge study analysis: how far do raters agree, and does the judge change the verdict?

A study pins a set of baseline runs, one per (test set, agent), all scored by the
same judge. Each baseline output can be scored again by other judges (re-judge
runs) and by a human (the calibration view). So every output has several raters:
the baseline judge, each re-judge, and the human. This module turns those scores
into three answers:

1. Agreement between every pair of raters: quadratic-weighted kappa with a
   bootstrap interval, exact agreement, pass/fail agreement and mean difference.
2. Per rater: how many outputs it scored, its mean score and pass rate, and for
   judges the latency and estimated cost of a call.
3. Per test set: which agent each rater would call the winner, and whether every
   judge picks the same one.

Pure functions over plain data, so the statistics are tested without a database.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from statistics import mean, median
from typing import Literal
from uuid import UUID

from src.services.calibration import bootstrap_ci, percentile_bootstrap, weighted_kappa
from src.services.pricing import estimate_cost, is_priced
from src.services.significance import pass_flip_test

# A case passes at judge_score >= 4, the threshold compute_stats uses.
PASS_SCORE = 4

HUMAN = "human"

# Two judges whose kappas with a reference rater are within this of each other
# are called equivalent. Fixed in docs/judge-study/PROTOCOL.md before the study.
EQUIVALENCE_MARGIN = 0.10

RaterKind = Literal["judge", "human"]
Reading = Literal["equivalent", "a_higher", "b_higher", "unclear"]


@dataclass(frozen=True)
class Rater:
    key: str
    label: str
    kind: RaterKind
    model: str | None = None


@dataclass(frozen=True)
class ScoredOutput:
    """One agent output (a baseline case result) and the score each rater gave it."""

    test_set_id: UUID
    agent_id: UUID
    test_case_id: UUID
    # Rater key -> 1-5 score. A missing key or None means that rater has no score.
    scores: Mapping[str, int | None]


@dataclass(frozen=True)
class CallUsage:
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class RaterSummary:
    key: str
    label: str
    kind: RaterKind
    model: str | None
    scored: int
    mean_score: float | None
    pass_rate: float | None
    # Judges only: the median call latency and the estimated cost of 100 calls.
    median_latency_ms: float | None
    cost_per_100_usd: float | None


@dataclass(frozen=True)
class PairAgreement:
    rater_a: str
    rater_b: str
    # Outputs both raters scored; every figure below is over these.
    n: int
    weighted_kappa: float | None
    ci_low: float | None
    ci_high: float | None
    exact_agreement: float | None
    # Share of outputs where both raters agree on pass (score >= 4) versus fail.
    pass_agreement: float | None
    # Mean of (a - b): positive means rater a scores higher.
    mean_difference: float | None


@dataclass(frozen=True)
class KappaDifference:
    """kappa(rater_a, reference) - kappa(rater_b, reference), on the same outputs."""

    rater_a: str
    rater_b: str
    reference: str
    # Outputs all three raters scored.
    n: int
    difference: float | None
    # Paired percentile bootstrap: each resample recomputes both kappas on the
    # same resampled outputs, so the interval reflects the pairing.
    ci_low: float | None
    ci_high: float | None
    # The protocol's decision rule, applied to the interval. None without one.
    reading: Reading | None


@dataclass(frozen=True)
class AgentResult:
    agent_id: UUID
    pass_rate: float | None
    mean_score: float | None


@dataclass(frozen=True)
class RaterVerdict:
    rater: str
    # Cases where this rater scored every agent's output. Pass rates are computed
    # over these only, so each agent is measured on the same cases.
    paired_cases: int
    agents: list[AgentResult]
    # The agent with the higher pass rate; None for a tie or no paired cases.
    winner: UUID | None
    # Exact sign test on cases whose pass/fail differs between the two agents.
    # Set only when the test set has exactly two agents.
    p_value: float | None


@dataclass(frozen=True)
class TestSetVerdict:
    test_set_id: UUID
    agent_ids: list[UUID]
    by_rater: list[RaterVerdict]
    # True when every judge with paired cases picks the same winner (a tie counts
    # as an outcome). None when fewer than two judges have paired cases.
    judges_agree: bool | None


@dataclass(frozen=True)
class StudyResults:
    outputs: int
    raters: list[RaterSummary]
    agreement: list[PairAgreement]
    kappa_differences: list[KappaDifference]
    verdicts: list[TestSetVerdict]


def analyse_study(
    outputs: Sequence[ScoredOutput],
    raters: Sequence[Rater],
    usage: Mapping[str, Sequence[CallUsage]] | None = None,
) -> StudyResults:
    """Summarise a study. ``raters`` sets the order of every list in the result."""
    usage = usage or {}
    return StudyResults(
        outputs=len(outputs),
        raters=[_summarise_rater(r, outputs, usage.get(r.key, ())) for r in raters],
        agreement=[pair_agreement(a.key, b.key, outputs) for a, b in combinations(raters, 2)],
        kappa_differences=_kappa_differences(outputs, raters),
        verdicts=_verdicts(outputs, raters),
    )


def pair_agreement(rater_a: str, rater_b: str, outputs: Sequence[ScoredOutput]) -> PairAgreement:
    pairs = [
        (a, b)
        for o in outputs
        if (a := _score(o, rater_a)) is not None and (b := _score(o, rater_b)) is not None
    ]
    n = len(pairs)
    if n == 0:
        return PairAgreement(rater_a, rater_b, 0, None, None, None, None, None, None)
    ci = bootstrap_ci(pairs)
    return PairAgreement(
        rater_a=rater_a,
        rater_b=rater_b,
        n=n,
        weighted_kappa=weighted_kappa(pairs),
        ci_low=ci[0] if ci else None,
        ci_high=ci[1] if ci else None,
        exact_agreement=sum(1 for a, b in pairs if a == b) / n,
        pass_agreement=sum(1 for a, b in pairs if _passed(a) == _passed(b)) / n,
        mean_difference=mean(a - b for a, b in pairs),
    )


def kappa_difference(
    outputs: Sequence[ScoredOutput], rater_a: str, rater_b: str, reference: str
) -> KappaDifference:
    """Does rater_a agree with the reference more than rater_b does?"""
    triples = [
        (a, b, r)
        for o in outputs
        if (a := _score(o, rater_a)) is not None
        and (b := _score(o, rater_b)) is not None
        and (r := _score(o, reference)) is not None
    ]
    ci = percentile_bootstrap(triples, _kappa_gap)
    return KappaDifference(
        rater_a=rater_a,
        rater_b=rater_b,
        reference=reference,
        n=len(triples),
        difference=_kappa_gap(triples),
        ci_low=ci[0] if ci else None,
        ci_high=ci[1] if ci else None,
        reading=_reading(ci),
    )


def _kappa_differences(
    outputs: Sequence[ScoredOutput], raters: Sequence[Rater]
) -> list[KappaDifference]:
    """Each pair of judges against the human, then against the first (baseline) judge."""
    judges = [r for r in raters if r.kind == "judge"]
    references = [r for r in raters if r.kind == "human"] + judges[:1]
    return [
        kappa_difference(outputs, a.key, b.key, ref.key)
        for ref in references
        for a, b in combinations([j for j in judges if j.key != ref.key], 2)
    ]


def _kappa_gap(triples: Sequence[tuple[int, int, int]]) -> float | None:
    kappa_a = weighted_kappa([(a, r) for a, _, r in triples])
    kappa_b = weighted_kappa([(b, r) for _, b, r in triples])
    if kappa_a is None or kappa_b is None:
        return None
    return kappa_a - kappa_b


def _reading(ci: tuple[float, float] | None) -> Reading | None:
    if ci is None:
        return None
    low, high = ci
    if -EQUIVALENCE_MARGIN < low and high < EQUIVALENCE_MARGIN:
        return "equivalent"
    if low > 0:
        return "a_higher"
    if high < 0:
        return "b_higher"
    return "unclear"


def _summarise_rater(
    rater: Rater, outputs: Sequence[ScoredOutput], calls: Sequence[CallUsage]
) -> RaterSummary:
    scores = [s for o in outputs if (s := _score(o, rater.key)) is not None]
    latencies = [c.latency_ms for c in calls if c.latency_ms is not None]
    costs = [
        estimate_cost(rater.model, c.input_tokens, c.output_tokens)
        for c in calls
        # An unpriced model's cost is unknown, shown as such, not as $0.00.
        if rater.model
        and is_priced(rater.model)
        and c.input_tokens is not None
        and c.output_tokens is not None
    ]
    return RaterSummary(
        key=rater.key,
        label=rater.label,
        kind=rater.kind,
        model=rater.model,
        scored=len(scores),
        mean_score=mean(scores) if scores else None,
        pass_rate=sum(1 for s in scores if _passed(s)) / len(scores) if scores else None,
        median_latency_ms=median(latencies) if latencies else None,
        cost_per_100_usd=mean(costs) * 100 if costs else None,
    )


def _verdicts(outputs: Sequence[ScoredOutput], raters: Sequence[Rater]) -> list[TestSetVerdict]:
    # test set -> agent -> test case -> output, keeping first-seen order.
    grouped: dict[UUID, dict[UUID, dict[UUID, ScoredOutput]]] = {}
    for o in outputs:
        grouped.setdefault(o.test_set_id, {}).setdefault(o.agent_id, {})[o.test_case_id] = o

    verdicts: list[TestSetVerdict] = []
    for test_set_id, by_agent in grouped.items():
        agent_ids = list(by_agent)
        by_rater = [_rater_verdict(r.key, agent_ids, by_agent) for r in raters]
        # H3 asks whether different judges pick the same winner, so each judge
        # model votes once, with its first pass; a repeat measures consistency.
        first_pass: dict[str, RaterVerdict] = {}
        for v, r in zip(by_rater, raters, strict=True):
            if r.kind == "judge" and v.paired_cases > 0:
                first_pass.setdefault(r.model or r.key, v)
        winners = {v.winner for v in first_pass.values()}
        verdicts.append(
            TestSetVerdict(
                test_set_id=test_set_id,
                agent_ids=agent_ids,
                by_rater=by_rater,
                judges_agree=len(winners) == 1 if len(first_pass) >= 2 else None,
            )
        )
    return verdicts


def _rater_verdict(
    rater: str,
    agent_ids: list[UUID],
    by_agent: Mapping[UUID, Mapping[UUID, ScoredOutput]],
) -> RaterVerdict:
    # Only cases this rater scored for every agent, so the agents face the same cases.
    case_ids = set.intersection(
        *(
            {case_id for case_id, o in by_agent[agent].items() if _score(o, rater) is not None}
            for agent in agent_ids
        )
    )
    agents: list[AgentResult] = []
    for agent in agent_ids:
        scores = [s for c in case_ids if (s := _score(by_agent[agent][c], rater)) is not None]
        agents.append(
            AgentResult(
                agent_id=agent,
                pass_rate=sum(1 for s in scores if _passed(s)) / len(scores) if scores else None,
                mean_score=mean(scores) if scores else None,
            )
        )

    winner: UUID | None = None
    rates = [(a.pass_rate, a.agent_id) for a in agents if a.pass_rate is not None]
    if rates:
        best = max(rate for rate, _ in rates)
        leaders = [agent for rate, agent in rates if rate == best]
        winner = leaders[0] if len(leaders) == 1 else None

    p_value: float | None = None
    if len(agent_ids) == 2 and case_ids:
        first, second = agent_ids
        flips = pass_flip_test(
            (
                _passed(_require(by_agent[first][c], rater)),
                _passed(_require(by_agent[second][c], rater)),
            )
            for c in case_ids
        )
        p_value = flips.p_value

    return RaterVerdict(
        rater=rater,
        paired_cases=len(case_ids),
        agents=agents,
        winner=winner,
        p_value=p_value,
    )


def _score(output: ScoredOutput, rater: str) -> int | None:
    # Off-scale values can only come from a direct database write, but weighted
    # kappa has no cell for them, so treat them as unscored rather than crash.
    score = output.scores.get(rater)
    return score if score is not None and 1 <= score <= 5 else None


def _require(output: ScoredOutput, rater: str) -> int:
    score = _score(output, rater)
    if score is None:
        raise ValueError(f"{rater} has no score for case {output.test_case_id}")
    return score


def _passed(score: int) -> bool:
    return score >= PASS_SCORE

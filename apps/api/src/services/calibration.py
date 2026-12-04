"""Judge-vs-human calibration metrics.

Cohen's kappa is the standard agreement-beyond-chance metric for two raters
on a categorical scale. Two forms are reported:

- Unweighted kappa treats 1-5 as nominal categories: a 4 vs 5 disagreement
  counts the same as a 1 vs 5.
- Quadratic-weighted kappa treats the scale as ordinal and penalises a
  disagreement by the square of its distance, so near-misses cost little. It is
  the usual headline metric for ordinal rating scales, and it comes with a
  bootstrap confidence interval because calibration samples are small.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import TypedDict, TypeVar

SCORES = (1, 2, 3, 4, 5)

# Below this many scored cases a confidence interval is too wide to mean anything.
MIN_CI_CASES = 10
BOOTSTRAP_RESAMPLES = 1000
# Fixed so the interval is the same every time the page loads.
BOOTSTRAP_SEED = 0

T = TypeVar("T")


class AgreementMetrics(TypedDict):
    """Shape returned by :func:`compute_agreement`."""

    scored_cases: int
    percent_agreement: float
    cohens_kappa: float | None
    weighted_kappa: float | None
    weighted_kappa_ci_low: float | None
    weighted_kappa_ci_high: float | None
    confusion_matrix: dict[int, dict[int, int]]


def empty_confusion_matrix() -> dict[int, dict[int, int]]:
    return {j: {h: 0 for h in SCORES} for j in SCORES}


def compute_agreement(pairs: Iterable[tuple[int, int]]) -> AgreementMetrics:
    """Compute agreement metrics from (judge_score, human_score) pairs.

    Returns a dict with percent_agreement, cohens_kappa (None when degenerate),
    and a 5x5 confusion matrix keyed by judge score then human score.
    """
    pairs_list = [(j, h) for j, h in pairs if j in SCORES and h in SCORES]
    n = len(pairs_list)

    matrix = empty_confusion_matrix()
    if n == 0:
        return {
            "scored_cases": 0,
            "percent_agreement": 0.0,
            "cohens_kappa": None,
            "weighted_kappa": None,
            "weighted_kappa_ci_low": None,
            "weighted_kappa_ci_high": None,
            "confusion_matrix": matrix,
        }

    agreements = 0
    judge_totals = dict.fromkeys(SCORES, 0)
    human_totals = dict.fromkeys(SCORES, 0)
    for j, h in pairs_list:
        matrix[j][h] += 1
        judge_totals[j] += 1
        human_totals[h] += 1
        if j == h:
            agreements += 1

    p_o = agreements / n
    p_e = sum((judge_totals[s] / n) * (human_totals[s] / n) for s in SCORES)
    kappa: float | None
    if n < 2 or abs(1.0 - p_e) < 1e-12:
        kappa = None
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)

    ci = bootstrap_ci(pairs_list)
    return {
        "scored_cases": n,
        "percent_agreement": p_o,
        "cohens_kappa": kappa,
        "weighted_kappa": weighted_kappa(pairs_list),
        "weighted_kappa_ci_low": ci[0] if ci else None,
        "weighted_kappa_ci_high": ci[1] if ci else None,
        "confusion_matrix": matrix,
    }


def weighted_kappa(pairs: Sequence[tuple[int, int]]) -> float | None:
    """Quadratic-weighted Cohen's kappa over 1-5 scores; None when undefined.

    kappa_w = 1 - sum(w * observed) / sum(w * expected), with w = (i - j)^2 and
    expected counts from the product of the two raters' marginals. The usual
    normalisation of w by (k - 1)^2 cancels in the ratio, so it is left out.
    """
    n = len(pairs)
    if n < 2:
        return None
    judge_totals = dict.fromkeys(SCORES, 0)
    human_totals = dict.fromkeys(SCORES, 0)
    observed = 0.0
    for j, h in pairs:
        judge_totals[j] += 1
        human_totals[h] += 1
        observed += (j - h) ** 2
    expected = sum(
        (j - h) ** 2 * judge_totals[j] * human_totals[h] / n for j in SCORES for h in SCORES
    )
    if expected == 0:
        # Both raters used a single, identical score: chance agreement is total.
        return None
    return 1.0 - observed / expected


def bootstrap_ci(
    pairs: Sequence[tuple[int, int]],
    *,
    level: float = 0.95,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float] | None:
    """Percentile bootstrap interval for the weighted kappa, resampling cases."""
    return percentile_bootstrap(pairs, weighted_kappa, level=level, resamples=resamples, seed=seed)


def resamples_of(items: Sequence[T], *, resamples: int, seed: int) -> Iterator[list[T]]:
    """Bootstrap resamples of ``items``: each draws len(items) with replacement.

    The same items, count and seed always give the same resamples, so several
    statistics computed from one call are resampled jointly.
    """
    rng = random.Random(seed)
    n = len(items)
    for _ in range(resamples):
        yield [items[rng.randrange(n)] for _ in range(n)]


def percentile_interval(
    values: Sequence[float], *, level: float, resamples: int
) -> tuple[float, float] | None:
    """The percentile interval of the defined resample values.

    None when the statistic was undefined in more than half the resamples.
    """
    # Mostly degenerate resamples (raters almost never vary): no honest interval.
    if len(values) < resamples // 2:
        return None
    ordered = sorted(values)
    # Cut the same number of values off each end, so the interval for -x is
    # exactly the negated interval for x: flipping a pair's order (A - B vs
    # B - A) must not move its bounds.
    cut = int((1.0 - level) / 2 * len(ordered))
    return ordered[cut], ordered[len(ordered) - 1 - cut]


def percentile_bootstrap(
    items: Sequence[T],
    statistic: Callable[[Sequence[T]], float | None],
    *,
    level: float = 0.95,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float] | None:
    """Percentile bootstrap interval for any statistic, resampling items.

    None below MIN_CI_CASES items, or when the statistic is undefined in more
    than half the resamples.
    """
    if len(items) < MIN_CI_CASES:
        return None
    values = [
        value
        for sample in resamples_of(items, resamples=resamples, seed=seed)
        if (value := statistic(sample)) is not None
    ]
    return percentile_interval(values, level=level, resamples=resamples)

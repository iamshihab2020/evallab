"""Is the candidate no worse than the baseline, within a tolerance?

Input: one (baseline passed, candidate passed) pair per case scored in both runs.
Output: one of three verdicts, with the numbers behind it.

Method
------
For each paired case, d = (candidate passed) - (baseline passed), one of -1, 0
or 1. The estimate is the mean of d: the candidate's pass rate minus the
baseline's, over the same cases.

Its interval is a percentile bootstrap over cases (Efron and Tibshirani, *An
Introduction to the Bootstrap*, 1993, ch. 13), two-sided at level 1 - alpha,
seeded so a swap's numbers never change.

With T the tolerance as a fraction:

- lower bound > -T: ``safe``. Even the pessimistic end loses less than T.
- upper bound < -T: ``not_safe``. Even the optimistic end loses more than T.
- otherwise: ``not_enough_data``.

Zero-count guard. When no case flipped from pass to fail, every bootstrap
resample has a difference of 0 or more, so the interval can never show a drop
and the method would call almost any sample "safe". The lower bound is then
replaced by -u, where u = 1 - (alpha/2)^(1/n) is the exact one-sided upper bound
on a rate after 0 events in n trials. The guard only guards the dangerous
direction: a false "safe" lets a worse model ship, a false "not safe" only
blocks a swap.

Known weakness: a percentile bootstrap under-covers at small n (Bowyer et al.,
arXiv 2503.01747). The guard and the minimum case count limit the damage; they
do not remove it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from .calibration import BOOTSTRAP_SEED, percentile_bootstrap
from .significance import pass_flip_test

Verdict = Literal["safe", "not_safe", "not_enough_data"]
Reason = Literal[
    "lower_bound_above_tolerance",
    "upper_bound_below_tolerance",
    "interval_crosses_tolerance",
    "too_few_cases",
]

# Below this many paired cases no interval is reported (as calibration does).
MIN_PAIRED_CASES = 10
RESAMPLES = 2_000
# Raised whenever this module's statistics change, so a stored result says which
# method produced it.
METHOD_VERSION = 1


@dataclass(frozen=True)
class SwapVerdict:
    verdict: Verdict
    reason: Reason
    tolerance_pp: float
    alpha: float
    paired_cases: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    # Percentage points, candidate minus baseline. Negative means a drop.
    difference_pp: float
    ci_low_pp: float | None
    ci_high_pp: float | None
    ci_level: float
    flips_to_pass: int
    flips_to_fail: int
    zero_count_guard: bool
    sign_test_p_value: float
    sign_test_reading: str
    resamples: int
    seed: int
    method_version: int


def zero_event_upper_bound(n: int, alpha: float) -> float:
    """The largest event rate consistent, at one-sided level alpha/2, with 0 in n."""
    bound: float = 1.0 - (alpha / 2) ** (1.0 / n)
    return bound


def _mean(values: Sequence[int]) -> float:
    return sum(values) / len(values)


def interval(diffs: Sequence[int], *, alpha: float) -> tuple[float | None, float | None, bool]:
    """The difference's interval as fractions, and whether the guard was used.

    ``diffs`` holds one -1, 0 or 1 per paired case. Below MIN_PAIRED_CASES there
    is no interval: (None, None, False). Used for the whole swap and, in
    services/slices.py, for each category on its own.
    """
    n = len(diffs)
    if n < MIN_PAIRED_CASES:
        return None, None, False
    bounds = percentile_bootstrap(
        diffs, _mean, level=1 - alpha, resamples=RESAMPLES, seed=BOOTSTRAP_SEED
    )
    if bounds is None:
        return None, None, False
    low, high = bounds
    if -1 in diffs:
        return low, high, False
    return min(low, -zero_event_upper_bound(n, alpha)), high, True


def decide(
    pairs: Sequence[tuple[bool, bool]],
    *,
    tolerance_pp: float,
    alpha: float = 0.05,
) -> SwapVerdict:
    """Decide a swap from (baseline passed, candidate passed) pairs."""
    if not 0 < tolerance_pp <= 100:
        raise ValueError("tolerance_pp must be above 0 and at most 100")
    if not 0 < alpha < 0.5:
        raise ValueError("alpha must be between 0 and 0.5")

    n = len(pairs)
    diffs = [int(cand) - int(base) for base, cand in pairs]
    to_pass = sum(1 for d in diffs if d == 1)
    to_fail = sum(1 for d in diffs if d == -1)
    baseline_rate = sum(1 for base, _ in pairs if base) / n if n else 0.0
    candidate_rate = sum(1 for _, cand in pairs if cand) / n if n else 0.0
    difference = _mean(diffs) if n else 0.0
    sign = pass_flip_test(pairs)
    tolerance = tolerance_pp / 100

    low, high, guard = interval(diffs, alpha=alpha)

    verdict: Verdict
    reason: Reason
    if low is None or high is None:
        verdict, reason = "not_enough_data", "too_few_cases"
    elif low > -tolerance:
        verdict, reason = "safe", "lower_bound_above_tolerance"
    elif high < -tolerance:
        verdict, reason = "not_safe", "upper_bound_below_tolerance"
    else:
        verdict, reason = "not_enough_data", "interval_crosses_tolerance"

    return SwapVerdict(
        verdict=verdict,
        reason=reason,
        tolerance_pp=tolerance_pp,
        alpha=alpha,
        paired_cases=n,
        baseline_pass_rate=baseline_rate,
        candidate_pass_rate=candidate_rate,
        difference_pp=difference * 100,
        ci_low_pp=None if low is None else low * 100,
        ci_high_pp=None if high is None else high * 100,
        ci_level=1 - alpha,
        flips_to_pass=to_pass,
        flips_to_fail=to_fail,
        zero_count_guard=guard,
        sign_test_p_value=sign.p_value,
        sign_test_reading=sign.verdict,
        resamples=RESAMPLES,
        seed=BOOTSTRAP_SEED,
        method_version=METHOD_VERSION,
    )

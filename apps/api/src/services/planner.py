"""How many paired cases a swap needs, and how small a tolerance some cases can confirm.

Setup
-----
Over n paired cases let d = (candidate passed) - (baseline passed), one of -1, 0
or 1. Let psi be the share of cases that flip either way (the discordant rate);
the interface calls 1 - psi the agreement. If the two models are equally good,
d has mean 0 and variance psi per case, so its mean over n cases has standard
error sqrt(psi / n).

The swap verdict (services/swap_verdict.py) says ``safe`` when the lower end of
a two-sided 1 - alpha interval for the mean of d is above -T, T the tolerance.
With the normal approximation that lower end is mean - z(1 - alpha/2) * se. For
equally good models it lands above -T with probability ``power`` when

    T = (z(1 - alpha/2) + z(power)) * sqrt(psi / n)
    n = (z(1 - alpha/2) + z(power))^2 * psi / T^2

Worked example: T = 5 points, agreement 85% (psi = 0.15), alpha = 0.05, power
0.80: (1.960 + 0.842)^2 * 0.15 / 0.05^2 = 470.9, so 471 cases.

This sizes the question the verdict answers: can a candidate that is truly as
good be shown to lose less than T? It does not size a test of "no difference"
(Connor, Biometrics 43, 1987, sizes that one, and gives 469 for the example).

Two rules of the verdict set floors the formula cannot see:

- Below MIN_PAIRED_CASES no interval is drawn at all.
- When no case flips to fail, the lower end is the exact zero-event bound
  1 - (alpha/2)^(1/n) (the zero-count guard). Equally good models with high
  agreement often flip none, so that bound must sit below T:
  n > ln(alpha/2) / ln(1 - T). For T = 5 points that is 72 cases.

Limits. The normal approximation is poor when few cases flip, the usual state
at 30 cases (Bowyer et al., arXiv 2503.01747), so the interface says "about".
Before a swap psi is a guess; after it, psi is measured from the paired cases
and carries a Wilson interval (Wilson, JASA 22, 1927), and every number derived
from it is also given at both ends of that interval.

Everything here is pure: values in, a frozen dataclass out.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import NormalDist

from .swap_verdict import MIN_PAIRED_CASES, zero_event_upper_bound

# Fixed, not editable: the chance an equally good candidate comes out safe.
POWER = 0.80
# Used before two runs are picked. A placeholder; no data stands behind it.
DEFAULT_AGREEMENT = 0.85


@dataclass(frozen=True)
class CasePlan:
    tolerance_pp: float
    alpha: float
    power: float
    # Share of paired cases where both models passed or both failed.
    agreement: float
    # Wilson interval at level 1 - alpha; None when the agreement was assumed.
    agreement_low: float | None
    agreement_high: float | None
    # Paired cases needed for this tolerance at that agreement, and at the
    # two ends of its interval.
    cases_needed: int
    cases_needed_low: int | None
    cases_needed_high: int | None
    # The paired cases there are, when known.
    cases: int | None
    # The smallest tolerance, in points, those cases could reliably show as
    # safe; None when the cases are unknown or below MIN_PAIRED_CASES.
    smallest_tolerance_pp: float | None
    smallest_tolerance_low_pp: float | None
    smallest_tolerance_high_pp: float | None


def _z_sum(alpha: float, power: float) -> float:
    normal = NormalDist()
    return normal.inv_cdf(1 - alpha / 2) + normal.inv_cdf(power)


def _check(alpha: float, power: float, discordant_rate: float) -> None:
    if not 0 < alpha < 0.5:
        raise ValueError("alpha must be between 0 and 0.5")
    if not 0.5 <= power < 1:
        raise ValueError("power must be at least 0.5 and below 1")
    if not 0 <= discordant_rate <= 1:
        raise ValueError("the discordant rate must be between 0 and 1")


def zero_fail_floor(tolerance_pp: float, alpha: float) -> int:
    """The fewest cases for which the zero-count guard's bound is below T."""
    tolerance = tolerance_pp / 100
    if tolerance >= 1:
        return 1
    return math.floor(math.log(alpha / 2) / math.log(1 - tolerance)) + 1


def cases_needed(
    tolerance_pp: float, discordant_rate: float, alpha: float, power: float = POWER
) -> int:
    """Paired cases needed for an equally good candidate to come out safe."""
    if not 0 < tolerance_pp <= 100:
        raise ValueError("tolerance_pp must be above 0 and at most 100")
    _check(alpha, power, discordant_rate)
    tolerance = tolerance_pp / 100
    normal = math.ceil(_z_sum(alpha, power) ** 2 * discordant_rate / tolerance**2)
    return max(normal, MIN_PAIRED_CASES, zero_fail_floor(tolerance_pp, alpha))


def smallest_tolerance_pp(
    cases: int, discordant_rate: float, alpha: float, power: float = POWER
) -> float | None:
    """The smallest tolerance, in points, these cases could reliably show as safe."""
    _check(alpha, power, discordant_rate)
    if cases < MIN_PAIRED_CASES:
        return None
    normal = _z_sum(alpha, power) * math.sqrt(discordant_rate / cases)
    return max(normal, zero_event_upper_bound(cases, alpha)) * 100


def wilson_interval(events: int, n: int, alpha: float) -> tuple[float, float]:
    """Two-sided 1 - alpha Wilson score interval for a proportion events / n."""
    if n <= 0 or not 0 <= events <= n:
        raise ValueError("need 0 <= events <= n and n > 0")
    z = NormalDist().inv_cdf(1 - alpha / 2)
    p = events / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def plan(
    *,
    tolerance_pp: float,
    alpha: float,
    agreement: float,
    cases: int | None = None,
    agreement_range: tuple[float, float] | None = None,
    power: float = POWER,
) -> CasePlan:
    """The plan at one agreement, and at both ends of its range when there is one."""
    low_agreement, high_agreement = agreement_range or (None, None)

    def needed(a: float | None) -> int | None:
        return None if a is None else cases_needed(tolerance_pp, 1 - a, alpha, power)

    def smallest(a: float | None) -> float | None:
        if a is None or cases is None:
            return None
        return smallest_tolerance_pp(cases, 1 - a, alpha, power)

    # Higher agreement means fewer flips, so fewer cases and a smaller tolerance:
    # the low end of each derived number comes from the high end of agreement.
    return CasePlan(
        tolerance_pp=tolerance_pp,
        alpha=alpha,
        power=power,
        agreement=agreement,
        agreement_low=low_agreement,
        agreement_high=high_agreement,
        cases_needed=cases_needed(tolerance_pp, 1 - agreement, alpha, power),
        cases_needed_low=needed(high_agreement),
        cases_needed_high=needed(low_agreement),
        cases=cases,
        smallest_tolerance_pp=smallest(agreement),
        smallest_tolerance_low_pp=smallest(high_agreement),
        smallest_tolerance_high_pp=smallest(low_agreement),
    )


def plan_from_pairs(
    pairs: Sequence[tuple[bool, bool]],
    *,
    tolerance_pp: float,
    alpha: float,
    power: float = POWER,
) -> CasePlan | None:
    """The plan with agreement measured from (baseline passed, candidate passed) pairs."""
    n = len(pairs)
    if n == 0:
        return None
    flips = sum(1 for base, cand in pairs if base != cand)
    psi_low, psi_high = wilson_interval(flips, n, alpha)
    return plan(
        tolerance_pp=tolerance_pp,
        alpha=alpha,
        agreement=1 - flips / n,
        cases=n,
        agreement_range=(1 - psi_high, 1 - psi_low),
        power=power,
    )

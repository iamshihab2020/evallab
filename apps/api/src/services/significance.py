"""Is the pass-rate difference between two runs more than noise?

An exact two-sided sign test on the paired cases whose pass/fail outcome flipped
between run A and run B (the exact form of McNemar's test). Cases that passed in
both runs, or failed in both, say nothing about the difference and are ignored.

Exact rather than the chi-squared approximation because flips are few: with a
30-case test set, ten flips is a lot, and the approximation is poor below ~25.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import comb
from typing import Literal

ALPHA = 0.05

Verdict = Literal["likely_real", "inconclusive", "no_flips"]


@dataclass(frozen=True)
class FlipTest:
    paired_cases: int
    flipped_to_pass: int  # failed in A, passed in B
    flipped_to_fail: int  # passed in A, failed in B
    p_value: float
    verdict: Verdict


def exact_sign_test(k: int, n: int) -> float:
    """Two-sided exact binomial p-value for k of n flips going one way, at p = 0.5."""
    if n == 0:
        return 1.0
    tail = min(k, n - k)
    p: float = 2 * sum(comb(n, i) for i in range(tail + 1)) / 2**n
    # Doubling counts the middle term twice when k == n / 2.
    return min(1.0, p)


def pass_flip_test(pairs: Iterable[tuple[bool, bool]]) -> FlipTest:
    """Test (passed_in_a, passed_in_b) pairs, one per case scored in both runs."""
    pairs_list = list(pairs)
    to_pass = sum(1 for a, b in pairs_list if not a and b)
    to_fail = sum(1 for a, b in pairs_list if a and not b)
    flips = to_pass + to_fail
    p_value = exact_sign_test(to_pass, flips)
    verdict: Verdict
    if flips == 0:
        verdict = "no_flips"
    elif p_value < ALPHA:
        verdict = "likely_real"
    else:
        verdict = "inconclusive"
    return FlipTest(
        paired_cases=len(pairs_list),
        flipped_to_pass=to_pass,
        flipped_to_fail=to_fail,
        p_value=p_value,
        verdict=verdict,
    )

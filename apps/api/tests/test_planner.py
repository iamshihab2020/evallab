"""Case planner: cases needed for a tolerance, and the smallest tolerance cases can confirm."""

from __future__ import annotations

import pytest

from src.services.planner import (
    POWER,
    cases_needed,
    plan,
    plan_from_pairs,
    smallest_tolerance_pp,
    wilson_interval,
    zero_fail_floor,
)
from src.services.swap_verdict import MIN_PAIRED_CASES, zero_event_upper_bound


def test_the_worked_example() -> None:
    # (1.960 + 0.842)^2 * 0.15 / 0.05^2 = 470.9
    assert cases_needed(5, 0.15, 0.05) == 471
    # Higher agreement, fewer flips: (2.802)^2 * 0.05 / 0.0025 = 157.0
    assert cases_needed(5, 0.05, 0.05) == 157
    assert POWER == 0.8


def test_more_cases_for_a_smaller_tolerance_or_lower_agreement() -> None:
    by_tolerance = [cases_needed(t, 0.15, 0.05) for t in (20, 10, 5, 2)]
    assert by_tolerance == sorted(by_tolerance)
    assert len(set(by_tolerance)) == len(by_tolerance)
    by_flips = [cases_needed(5, psi, 0.05) for psi in (0.1, 0.2, 0.4, 0.8)]
    assert by_flips == sorted(by_flips)
    assert len(set(by_flips)) == len(by_flips)


def test_no_flips_still_needs_the_zero_failure_floor() -> None:
    # Equally good models that never disagree: the verdict's zero-failure bound
    # decides, and 1 - 0.025^(1/n) only falls below 5 points at n = 72.
    assert zero_fail_floor(5, 0.05) == 72
    assert cases_needed(5, 0.0, 0.05) == 72
    # A wide tolerance hits the verdict's minimum case count instead.
    assert cases_needed(50, 0.0, 0.05) == MIN_PAIRED_CASES


@pytest.mark.parametrize(("tolerance_pp", "alpha"), [(5, 0.05), (2, 0.05), (10, 0.1), (25, 0.01)])
def test_the_zero_failure_floor_is_the_first_n_below_the_tolerance(
    tolerance_pp: float, alpha: float
) -> None:
    n = zero_fail_floor(tolerance_pp, alpha)
    assert zero_event_upper_bound(n, alpha) < tolerance_pp / 100
    assert zero_event_upper_bound(n - 1, alpha) >= tolerance_pp / 100


def test_the_smallest_tolerance_for_thirty_cases() -> None:
    # 2.802 * sqrt(0.15 / 30) = 0.198
    assert smallest_tolerance_pp(30, 0.15, 0.05) == pytest.approx(19.81, abs=0.01)
    # With no flips, the zero-failure bound: 1 - 0.025^(1/30) = 0.1157
    assert smallest_tolerance_pp(30, 0.0, 0.05) == pytest.approx(11.57, abs=0.01)
    assert smallest_tolerance_pp(MIN_PAIRED_CASES - 1, 0.15, 0.05) is None


@pytest.mark.parametrize("cases", [10, 30, 100, 471, 2000])
@pytest.mark.parametrize("psi", [0.0, 0.05, 0.15, 0.5, 1.0])
def test_the_two_directions_agree(cases: int, psi: float) -> None:
    smallest = smallest_tolerance_pp(cases, psi, 0.05)
    assert smallest is not None
    # A tolerance just above the smallest needs no more cases than there are...
    assert cases_needed(smallest + 1e-6, psi, 0.05) <= cases
    # ...and the cases a tolerance needs can confirm that tolerance.
    needed = cases_needed(5, psi, 0.05)
    reached = smallest_tolerance_pp(needed, psi, 0.05)
    assert reached is not None and reached <= 5


@pytest.mark.parametrize(
    ("tolerance_pp", "psi", "alpha"),
    [(0, 0.15, 0.05), (101, 0.15, 0.05), (5, -0.1, 0.05), (5, 1.1, 0.05), (5, 0.15, 0.5)],
)
def test_out_of_range_inputs_are_refused(tolerance_pp: float, psi: float, alpha: float) -> None:
    with pytest.raises(ValueError):
        cases_needed(tolerance_pp, psi, alpha)


def test_wilson_interval() -> None:
    low, high = wilson_interval(5, 30, 0.05)
    assert low == pytest.approx(0.0734, abs=1e-4)
    assert high == pytest.approx(0.3356, abs=1e-4)
    assert wilson_interval(0, 30, 0.05)[0] == 0.0
    assert wilson_interval(30, 30, 0.05)[1] == 1.0
    with pytest.raises(ValueError):
        wilson_interval(1, 0, 0.05)


def test_an_assumed_agreement_has_no_range() -> None:
    p = plan(tolerance_pp=5, alpha=0.05, agreement=0.85, cases=30)
    assert p.cases_needed == 471
    assert p.smallest_tolerance_pp == pytest.approx(19.81, abs=0.01)
    assert p.agreement_low is None and p.cases_needed_low is None
    assert p.smallest_tolerance_low_pp is None
    assert plan(tolerance_pp=5, alpha=0.05, agreement=0.85).smallest_tolerance_pp is None


def test_a_measured_agreement_carries_its_range() -> None:
    pairs = [(True, False)] * 3 + [(False, True)] * 2 + [(True, True)] * 25
    p = plan_from_pairs(pairs, tolerance_pp=5, alpha=0.05)
    assert p is not None
    assert p.cases == 30
    assert p.agreement == pytest.approx(25 / 30)
    assert p.agreement_low is not None and p.agreement_high is not None
    assert p.agreement_low < p.agreement < p.agreement_high
    # Higher agreement needs fewer cases, so the high end of agreement gives
    # the low end of every number derived from it.
    assert p.cases_needed_low is not None and p.cases_needed_high is not None
    assert p.cases_needed_low < p.cases_needed < p.cases_needed_high
    assert p.smallest_tolerance_low_pp is not None and p.smallest_tolerance_high_pp is not None
    assert p.smallest_tolerance_pp is not None
    assert p.smallest_tolerance_low_pp < p.smallest_tolerance_pp < p.smallest_tolerance_high_pp


def test_no_pairs_no_plan() -> None:
    assert plan_from_pairs([], tolerance_pp=5, alpha=0.05) is None

"""The swap verdict: is the candidate no worse than the baseline, within a tolerance?

Pairs are (baseline passed, candidate passed), one per case scored in both runs.
"""

from __future__ import annotations

import math

import pytest

from src.services.swap_verdict import (
    MIN_PAIRED_CASES,
    decide,
    zero_event_upper_bound,
)

PASS_PASS = (True, True)
FAIL_FAIL = (False, False)
TO_FAIL = (True, False)  # passed on baseline, failed on candidate
TO_PASS = (False, True)


def pairs(*, both: int = 0, neither: int = 0, to_fail: int = 0, to_pass: int = 0) -> list:
    return [PASS_PASS] * both + [FAIL_FAIL] * neither + [TO_FAIL] * to_fail + [TO_PASS] * to_pass


# --- the three verdicts ----------------------------------------------------


def test_safe_when_the_whole_interval_is_above_the_tolerance() -> None:
    # 300 cases, 3 flips each way: the difference is 0 and tightly bounded.
    v = decide(pairs(both=200, neither=94, to_fail=3, to_pass=3), tolerance_pp=5)
    assert v.verdict == "safe"
    assert v.reason == "lower_bound_above_tolerance"
    assert v.difference_pp == 0
    assert v.ci_low_pp is not None and v.ci_low_pp > -5


def test_not_safe_when_the_whole_interval_is_below_the_tolerance() -> None:
    # 40 of 100 cases flipped to fail, none to pass: a 40-point drop.
    v = decide(pairs(both=50, neither=10, to_fail=40), tolerance_pp=5)
    assert v.verdict == "not_safe"
    assert v.reason == "upper_bound_below_tolerance"
    assert v.difference_pp == pytest.approx(-40)
    assert v.ci_high_pp is not None and v.ci_high_pp < -5


def test_not_enough_data_when_the_interval_crosses_the_tolerance() -> None:
    # The plan's example: 30 cases, 3 to fail, 2 to pass.
    v = decide(pairs(both=22, neither=3, to_fail=3, to_pass=2), tolerance_pp=5)
    assert v.verdict == "not_enough_data"
    assert v.reason == "interval_crosses_tolerance"
    assert v.difference_pp == pytest.approx(-100 / 30)
    assert v.ci_low_pp is not None and v.ci_high_pp is not None
    assert v.ci_low_pp < -5 < v.ci_high_pp


# --- numbers in the result ---------------------------------------------------


def test_pass_rates_cover_paired_cases_and_differ_by_exactly_the_difference() -> None:
    v = decide(pairs(both=22, neither=3, to_fail=3, to_pass=2), tolerance_pp=5)
    assert v.paired_cases == 30
    assert v.baseline_pass_rate == pytest.approx(25 / 30)
    assert v.candidate_pass_rate == pytest.approx(24 / 30)
    assert (v.candidate_pass_rate - v.baseline_pass_rate) * 100 == pytest.approx(v.difference_pp)
    assert (v.flips_to_pass, v.flips_to_fail) == (2, 3)


def test_the_sign_test_is_kept_as_a_secondary_reading() -> None:
    v = decide(pairs(both=20, to_fail=8), tolerance_pp=5)
    assert v.sign_test_reading == "likely_real"
    assert v.sign_test_p_value == pytest.approx(2 / 256)


def test_the_interval_level_follows_alpha() -> None:
    data = pairs(both=60, neither=20, to_fail=12, to_pass=8)
    wide = decide(data, tolerance_pp=5, alpha=0.01)
    narrow = decide(data, tolerance_pp=5, alpha=0.2)
    assert wide.ci_level == pytest.approx(0.99)
    assert wide.ci_low_pp is not None and narrow.ci_low_pp is not None
    assert wide.ci_high_pp is not None and narrow.ci_high_pp is not None
    assert wide.ci_low_pp <= narrow.ci_low_pp
    assert wide.ci_high_pp >= narrow.ci_high_pp


def test_same_input_gives_the_same_interval() -> None:
    data = pairs(both=60, neither=20, to_fail=12, to_pass=8)
    assert decide(data, tolerance_pp=5) == decide(data, tolerance_pp=5)


def test_swapping_sides_negates_the_difference_and_interval() -> None:
    data = pairs(both=60, neither=20, to_fail=12, to_pass=8)
    flipped = [(b, a) for a, b in data]
    v, w = decide(data, tolerance_pp=5), decide(flipped, tolerance_pp=5)
    assert w.difference_pp == pytest.approx(-v.difference_pp)
    assert w.ci_low_pp == pytest.approx(-v.ci_high_pp)  # type: ignore[operator]
    assert w.ci_high_pp == pytest.approx(-v.ci_low_pp)  # type: ignore[operator]


# --- degenerate cases --------------------------------------------------------


def test_too_few_cases_has_no_interval() -> None:
    v = decide(pairs(both=MIN_PAIRED_CASES - 1), tolerance_pp=5)
    assert v.verdict == "not_enough_data"
    assert v.reason == "too_few_cases"
    assert v.ci_low_pp is None and v.ci_high_pp is None


def test_zero_event_bound_is_the_exact_one_sided_bound() -> None:
    # 1 - (alpha/2)^(1/n): the largest rate still consistent with 0 events in n.
    assert zero_event_upper_bound(30, 0.05) == pytest.approx(1 - 0.025 ** (1 / 30))
    assert zero_event_upper_bound(30, 0.05) == pytest.approx(0.1158, abs=1e-4)


def test_thirty_cases_with_no_flips_is_not_enough_data() -> None:
    """The bootstrap alone would say "safe": it cannot draw a drop that never happened."""
    v = decide(pairs(both=25, neither=5), tolerance_pp=5)
    assert v.verdict == "not_enough_data"
    assert v.zero_count_guard is True
    assert v.ci_low_pp == pytest.approx(-100 * zero_event_upper_bound(30, 0.05))


@pytest.mark.parametrize(("n", "expected"), [(72, "safe"), (71, "not_enough_data")])
def test_no_flips_needs_72_cases_for_safe_at_five_points(n: int, expected: str) -> None:
    v = decide(pairs(both=n), tolerance_pp=5)
    assert v.verdict == expected


def test_the_guard_also_applies_when_cases_only_improved() -> None:
    v = decide(pairs(both=20, to_pass=10), tolerance_pp=5)
    assert v.zero_count_guard is True
    assert v.ci_low_pp == pytest.approx(-100 * zero_event_upper_bound(30, 0.05))
    assert v.verdict == "not_enough_data"


def test_no_guard_when_some_case_flipped_to_fail() -> None:
    assert decide(pairs(both=25, to_fail=2, to_pass=3), tolerance_pp=5).zero_count_guard is False


def test_boundaries_are_strict() -> None:
    # A lower bound exactly on the tolerance line is not "above" it.
    v = decide(pairs(both=72), tolerance_pp=100 * zero_event_upper_bound(72, 0.05))
    assert v.verdict == "not_enough_data"


@pytest.mark.parametrize(
    ("tolerance", "alpha"), [(0, 0.05), (-1, 0.05), (101, 0.05), (5, 0), (5, 0.5)]
)
def test_bad_settings_are_refused(tolerance: float, alpha: float) -> None:
    with pytest.raises(ValueError):
        decide(pairs(both=50), tolerance_pp=tolerance, alpha=alpha)


def test_values_are_finite() -> None:
    v = decide(pairs(both=12, to_fail=1), tolerance_pp=5)
    for value in (v.difference_pp, v.ci_low_pp, v.ci_high_pp):
        assert value is not None and math.isfinite(value)

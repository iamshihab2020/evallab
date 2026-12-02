"""Exact sign test on pass/fail flips between two runs."""

from __future__ import annotations

import pytest

from src.services.significance import exact_sign_test, pass_flip_test


def test_no_flips_is_not_significant() -> None:
    t = pass_flip_test([(True, True), (False, False), (True, True)])
    assert t.flipped_to_pass == 0
    assert t.flipped_to_fail == 0
    assert t.p_value == 1.0
    assert t.verdict == "no_flips"


def test_balanced_flips_are_inconclusive() -> None:
    t = pass_flip_test([(False, True)] * 3 + [(True, False)] * 3)
    assert t.p_value == 1.0
    assert t.verdict == "inconclusive"


def test_one_sided_flips_are_likely_real() -> None:
    # 8 of 8 flips go fail -> pass: p = 2 / 2^8 = 0.0078.
    t = pass_flip_test([(False, True)] * 8 + [(True, True)] * 20)
    assert t.paired_cases == 28
    assert t.flipped_to_pass == 8
    assert t.p_value == pytest.approx(2 / 256)
    assert t.verdict == "likely_real"


def test_five_of_five_is_not_enough() -> None:
    # The smallest one-sided result that clears 0.05 is 6 of 6 (p = 0.031).
    assert exact_sign_test(5, 5) == pytest.approx(0.0625)
    assert exact_sign_test(6, 6) == pytest.approx(0.03125)


def test_matches_known_binomial_values() -> None:
    # 9 vs 2 flips: two-sided exact p = 0.0654 (scipy.stats.binomtest(2, 11)).
    assert exact_sign_test(2, 11) == pytest.approx(0.065429, abs=1e-6)
    assert exact_sign_test(9, 11) == pytest.approx(0.065429, abs=1e-6)

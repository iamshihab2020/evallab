"""A swap's paired cases split by category: counts, intervals, order, names."""

from __future__ import annotations

import pytest

from src.services.slices import case_slices, slices
from src.services.swap_verdict import decide

PASS_FAIL = (True, False)
FAIL_PASS = (False, True)
BOTH_PASS = (True, True)


def _cases(*categories: str | None) -> list[dict[str, object]]:
    return [{"id": f"c{i}", "position": i, "category": c} for i, c in enumerate(categories)]


def test_categories_group_ignoring_case_and_spacing() -> None:
    names = case_slices(
        _cases("Billing", " billing ", "BILLING", "refunds", None, "  ", "two  words")
    )
    assert names == {
        "c0": "Billing",  # the first spelling names the slice
        "c1": "Billing",
        "c2": "Billing",
        "c3": "refunds",
        "c4": None,
        "c5": None,  # only spaces: no category
        "c6": "two words",
    }


def test_counts_and_rates_within_a_slice() -> None:
    pairs = (
        [("billing", *PASS_FAIL)] * 3 + [("billing", *FAIL_PASS)] + [("billing", *BOTH_PASS)] * 8
    )
    (row,) = slices(pairs, alpha=0.05)
    assert (row.name, row.paired_cases, row.to_fail, row.to_pass) == ("billing", 12, 3, 1)
    assert row.baseline_pass_rate == pytest.approx(11 / 12)
    assert row.candidate_pass_rate == pytest.approx(9 / 12)
    assert row.difference_pp == pytest.approx(-200 / 12)


def test_below_ten_cases_a_slice_is_too_small_and_has_no_interval() -> None:
    nine = slices([("refunds", *PASS_FAIL)] + [("refunds", *BOTH_PASS)] * 8, alpha=0.05)[0]
    assert nine.too_small is True
    assert nine.ci_low_pp is None and nine.ci_high_pp is None
    assert nine.difference_pp == pytest.approx(-100 / 9)

    ten = slices([("refunds", *PASS_FAIL)] + [("refunds", *BOTH_PASS)] * 9, alpha=0.05)[0]
    assert ten.too_small is False
    assert ten.ci_low_pp is not None and ten.ci_high_pp is not None
    assert ten.ci_low_pp <= ten.difference_pp <= ten.ci_high_pp


def test_a_slice_interval_matches_the_swaps_own_method() -> None:
    pairs = [PASS_FAIL] * 3 + [FAIL_PASS] + [BOTH_PASS] * 12
    whole = decide(pairs, tolerance_pp=5, alpha=0.05)
    (row,) = slices([("billing", *p) for p in pairs], alpha=0.05)
    assert (row.ci_low_pp, row.ci_high_pp) == (whole.ci_low_pp, whole.ci_high_pp)
    assert row.zero_count_guard is whole.zero_count_guard is False


def test_the_zero_count_guard_applies_to_a_slice_with_no_failures() -> None:
    (row,) = slices([("billing", *FAIL_PASS)] + [("billing", *BOTH_PASS)] * 11, alpha=0.05)
    assert row.zero_count_guard is True
    assert row.ci_low_pp is not None and row.ci_low_pp < 0


def test_weighted_slice_differences_add_up_to_the_swaps() -> None:
    pairs = (
        [("billing", *PASS_FAIL)] * 3
        + [("billing", *BOTH_PASS)] * 9
        + [("refunds", *FAIL_PASS)] * 2
        + [("refunds", *BOTH_PASS)] * 4
        + [(None, *PASS_FAIL)]
        + [(None, *BOTH_PASS)] * 11
    )
    rows = slices(pairs, alpha=0.05)
    whole = decide([(b, c) for _, b, c in pairs], tolerance_pp=5, alpha=0.05)
    weighted = sum(r.difference_pp * r.paired_cases for r in rows) / len(pairs)
    assert weighted == pytest.approx(whole.difference_pp)
    assert sum(r.to_fail for r in rows) == whole.flips_to_fail
    assert sum(r.to_pass for r in rows) == whole.flips_to_pass


def test_judged_slices_come_first_then_the_largest_drop_then_the_name() -> None:
    pairs = (
        # Judged, -10 points each: the name decides, no category last.
        [("Zebra", *PASS_FAIL)]
        + [("Zebra", *BOTH_PASS)] * 9
        + [("apples", *PASS_FAIL)]
        + [("apples", *BOTH_PASS)] * 9
        + [(None, *PASS_FAIL)]
        + [(None, *BOTH_PASS)] * 9
        # Judged, no change.
        + [("steady", *BOTH_PASS)] * 10
        # Too small, though -100 points: still after every judged slice.
        + [("tiny", *PASS_FAIL)]
    )
    rows = slices(pairs, alpha=0.05)
    assert [r.name for r in rows] == ["apples", "Zebra", None, "steady", "tiny"]


def test_the_same_pairs_give_the_same_slices() -> None:
    pairs = [("billing", *PASS_FAIL)] * 2 + [("billing", *BOTH_PASS)] * 10
    assert slices(pairs, alpha=0.05) == slices(pairs, alpha=0.05)


def test_no_paired_case_gives_no_slice() -> None:
    assert slices([], alpha=0.05) == []

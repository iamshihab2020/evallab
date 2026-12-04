"""Behaviour drift: differences in checks between two runs, with intervals and flags."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest

from src.services.checks import compute_checks
from src.services.drift import DriftRow, drift_rows


def _c(text: str, tokens: int | None = None) -> dict[str, Any]:
    out = compute_checks(text, tokens=tokens, max_tokens=None, schema=None)
    assert out is not None
    return out


def _pairs(
    baseline: list[dict[str, Any]], candidate: list[dict[str, Any]]
) -> list[tuple[UUID, dict[str, Any], dict[str, Any]]]:
    return [(uuid4(), a, b) for a, b in zip(baseline, candidate, strict=True)]


def _by_check(rows: list[DriftRow]) -> dict[str, DriftRow]:
    return {r.check: r for r in rows}


TABLE = "| a | b |\n|---|---|\n| 1 | 2 |"


def test_identical_runs_show_no_drift() -> None:
    outputs = [_c(f"answer {i} " * (i + 1)) for i in range(30)]
    rows = drift_rows(_pairs(outputs, outputs))
    assert rows
    for row in rows:
        assert row.difference == 0
        assert row.flagged is False
        assert row.case_ids_changed == []


def test_below_ten_pairs_there_is_no_interval_and_no_flag() -> None:
    rows = _by_check(drift_rows(_pairs([_c("short")] * 9, [_c(TABLE)] * 9)))
    assert rows["has_table"].difference == 100
    assert rows["has_table"].ci_low is None
    assert rows["has_table"].flagged is False


def test_a_planted_table_habit_is_flagged() -> None:
    baseline = [_c("Plain answer.")] * 30
    candidate = [_c(TABLE)] * 20 + [_c("Plain answer.")] * 10
    pairs = _pairs(baseline, candidate)
    row = _by_check(drift_rows(pairs))["has_table"]
    assert row.baseline == 0
    assert row.candidate == pytest.approx(200 / 3)
    assert row.difference == pytest.approx(200 / 3)
    assert row.ci_low is not None and row.ci_low > 0
    assert row.flagged is True
    assert row.case_ids_changed == [cid for cid, _, _ in pairs[:20]]


def test_a_few_changes_all_one_way_need_the_sign_test_too() -> None:
    # 4 of 30: the bootstrap interval excludes 0, but 4 of 4 flips one way has
    # an exact p of 0.125, so the row is not flagged.
    baseline = [_c("Plain answer.")] * 30
    candidate = [_c(TABLE)] * 4 + [_c("Plain answer.")] * 26
    row = _by_check(drift_rows(_pairs(baseline, candidate)))["has_table"]
    assert row.ci_low is not None and row.ci_low > 0
    assert row.flagged is False


def test_lengths_are_flagged_only_past_a_fifth_of_the_baseline() -> None:
    baseline = [_c("word " * 100) for _ in range(30)]
    doubled = [_c("word " * 200) for _ in range(30)]
    slightly = [_c("word " * (110 + i % 3)) for i in range(30)]
    long_row = _by_check(drift_rows(_pairs(baseline, doubled)))["words"]
    assert long_row.difference == 100 and long_row.flagged is True
    small_row = _by_check(drift_rows(_pairs(baseline, slightly)))["words"]
    assert small_row.ci_low is not None and small_row.ci_low > 0
    assert small_row.flagged is False


def test_tokens_and_unknowns_are_left_out() -> None:
    # Re-judged and imported runs have no token counts, so no tokens or
    # cut-off row; no schema, so no schema row; no tool calls, no tool rows.
    rows = _by_check(drift_rows(_pairs([_c("a", tokens=5)] * 12, [_c("b")] * 12)))
    assert "tokens" not in rows
    assert "cut_off" not in rows
    assert "schema_valid" not in rows
    assert "tool_call_changed" not in rows
    both = _by_check(drift_rows(_pairs([_c("a", tokens=5)] * 12, [_c("b", tokens=9)] * 12)))
    assert both["tokens"].difference == 4


def test_a_changed_tool_call_is_counted_against_the_baseline() -> None:
    call = '{"name": "lookup", "arguments": {"order": 1}}'
    other = '{"name": "search", "arguments": {"order": 1}}'
    more_keys = '{"name": "lookup", "arguments": {"order": 1, "user": 2}}'
    baseline = [_c(call)] * 30
    candidate = [_c(call)] * 10 + [_c(other)] * 10 + [_c(more_keys)] * 5 + [_c("Sure!")] * 5
    rows = _by_check(drift_rows(_pairs(baseline, candidate)))
    changed = rows["tool_call_changed"]
    assert changed.n == 30
    assert changed.baseline == 0
    assert changed.candidate == pytest.approx(200 / 3)
    assert changed.flagged is True
    assert rows["tool_call"].candidate == pytest.approx(500 / 6)


def test_the_same_pairs_give_the_same_interval() -> None:
    baseline = [_c("word " * (50 + i)) for i in range(30)]
    candidate = [_c("word " * (60 + (i * 7) % 20)) for i in range(30)]
    pairs = _pairs(baseline, candidate)
    assert drift_rows(pairs) == drift_rows(pairs)

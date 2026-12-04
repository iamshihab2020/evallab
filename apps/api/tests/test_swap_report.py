"""The report's canonical form and hash, and how cases become rows."""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

from src.services.swap_report import (
    canonical_bytes,
    case_rows,
    normalize,
    report_hash,
    settings_changed,
)

# --- canonical form ------------------------------------------------------------


def test_canonical_bytes_sort_keys_drop_spaces_and_keep_unicode() -> None:
    doc = {"b": [1, {"z": None, "a": True}], "a": "café → 東京"}
    assert canonical_bytes(doc) == ('{"a":"café → 東京","b":[1,{"a":true,"z":null}]}'.encode())


def test_floats_are_rounded_to_six_decimals_everywhere() -> None:
    doc = {"x": 1 / 3, "nested": [{"y": -100 / 30}], "whole": 5.0}
    assert canonical_bytes(doc) == b'{"nested":[{"y":-3.333333}],"whole":5.0,"x":0.333333}'


def test_negative_zero_is_written_as_zero() -> None:
    # Postgres cannot store -0, so a stored report would never hash the same.
    assert canonical_bytes({"x": -0.0, "y": -1e-9}) == b'{"x":0.0,"y":0.0}'


def test_booleans_and_integers_are_left_alone() -> None:
    assert normalize({"a": True, "b": 3, "c": [False]}) == {"a": True, "b": 3, "c": [False]}


def test_the_hash_is_sha256_of_the_canonical_bytes() -> None:
    doc = {"verdict": "safe", "difference_pp": -1.25}
    assert report_hash(doc) == hashlib.sha256(canonical_bytes(doc)).hexdigest()


def test_key_order_and_float_noise_do_not_change_the_hash() -> None:
    assert report_hash({"a": 0.1 + 0.2, "b": 1}) == report_hash({"b": 1, "a": 0.3})


def test_normalizing_twice_changes_nothing() -> None:
    doc = {"x": 2 / 3, "y": [1e-7, -0.0, 12.3456789]}
    once = normalize(doc)
    assert normalize(once) == once
    # A JSON round trip, as JSONB storage does, keeps the bytes too.
    assert canonical_bytes(json.loads(json.dumps(once))) == canonical_bytes(once)


def test_any_change_to_a_value_changes_the_hash() -> None:
    base: dict[str, Any] = {"cases": [{"baseline_score": 5, "candidate_score": 4}]}
    edited: dict[str, Any] = {"cases": [{"baseline_score": 5, "candidate_score": 5}]}
    assert report_hash(base) != report_hash(edited)


# --- case rows ----------------------------------------------------------------------


def _cr(run: str, case: UUID, score: int | None, error: str | None = None) -> Any:
    return SimpleNamespace(run_id=run, test_case_id=case, judge_score=score, error=error)


def test_rows_follow_the_snapshot_and_name_each_outcome() -> None:
    c = [uuid4() for _ in range(7)]
    stray = uuid4()  # has results but is not in the snapshot: sorts last
    positions = {cid: i for i, cid in enumerate(c)}
    baseline = [
        _cr("a", c[0], 5),
        _cr("a", c[1], 2),
        _cr("a", c[2], 4),
        _cr("a", c[3], 1),
        _cr("a", c[4], 5),
        _cr("a", c[5], 5),
        _cr("a", stray, 5),
    ]
    candidate = [
        _cr("b", stray, 5),
        _cr("b", c[6], 5),
        _cr("b", c[4], None, error="timeout"),
        _cr("b", c[3], 4),
        _cr("b", c[2], 3),
        _cr("b", c[1], 1),
        _cr("b", c[0], 4),
    ]
    rows = case_rows(baseline, candidate, positions)
    assert [(r.position, r.outcome) for r in rows] == [
        (0, "both_pass"),
        (1, "both_fail"),
        (2, "to_fail"),
        (3, "to_pass"),
        (4, "excluded"),
        (5, "unpaired"),
        (6, "unpaired"),
        (None, "both_pass"),
    ]
    assert (rows[5].baseline_score, rows[5].candidate_score) == (5, None)
    assert (rows[6].baseline_score, rows[6].candidate_score) == (None, 5)


def test_a_score_of_four_passes_and_three_fails() -> None:
    c = uuid4()
    (row,) = case_rows([_cr("a", c, 4)], [_cr("b", c, 3)], {c: 0})
    assert row.outcome == "to_fail"


# --- settings besides the model --------------------------------------------------


def _v(**changes: Any) -> Any:
    base = {"model": "m", "system_prompt": "p", "temperature": 0.2, "max_tokens": 512}
    return SimpleNamespace(**{**base, **changes})


def test_settings_changed_ignores_the_model_and_names_the_rest() -> None:
    assert settings_changed(_v(), _v(model="other")) == []
    assert settings_changed(_v(), _v(max_tokens=1024, system_prompt="q")) == [
        "system_prompt",
        "max_tokens",
    ]


def test_settings_are_unknown_when_a_version_is_gone() -> None:
    assert settings_changed(_v(), None) is None
    assert settings_changed(None, _v()) is None

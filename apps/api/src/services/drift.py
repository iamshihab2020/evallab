"""Behaviour drift: how the checks on two runs' outputs differ, case by case.

Input: one (case id, baseline checks, candidate checks) triple per case with an
output in both runs, in case order. Output: one row per check.

Method
------
For case i let a_i and b_i be the baseline's and the candidate's value: a
number for lengths, 0 or 1 for a yes/no check ("has a table"). The difference
is mean(b_i - a_i), in percentage points for yes/no checks. Its interval is a
95% percentile bootstrap over cases, 1,000 resamples, seed 0, none below 10
pairs, as calibration.py does (Efron and Tibshirani, 1993).

A row is flagged when the interval excludes 0 and the difference is big
enough to matter: 5 points for a yes/no check, 20% of the baseline's mean for a
length. A yes/no check must also pass the exact sign test on the cases that
changed (significance.py): with a handful of changes all one way, a percentile
bootstrap excludes 0 where the exact test does not (4 of 4 gives p = 0.125).

"Calls another tool" is paired against the baseline itself: over the cases
where the baseline wrote a tool call, a_i = 0 and b_i = 1 when the candidate
wrote none, or one with a different name or argument keys.

Drift is descriptive. It never changes a swap's verdict. About ten rows at 95%
means roughly one false flag in two reports when nothing changed; no
correction is applied, and the interface says so.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from .calibration import BOOTSTRAP_RESAMPLES, BOOTSTRAP_SEED, percentile_bootstrap
from .significance import ALPHA, exact_sign_test

LEVEL = 0.95
RATE_FLOOR_PP = 5.0
LENGTH_FLOOR_SHARE = 0.20

Checks = Mapping[str, Any]
Kind = Literal["number", "rate"]


@dataclass(frozen=True)
class DriftRow:
    check: str
    kind: Kind
    baseline: float
    candidate: float
    # Candidate minus baseline: percentage points for rates, units for numbers.
    difference: float
    ci_low: float | None
    ci_high: float | None
    flagged: bool
    # Pairs the row is computed over; a check unknown on either side is skipped.
    n: int
    # Rates only: the cases where the value differs between the two runs.
    case_ids_changed: list[UUID]


def _number(key: str) -> Callable[[Checks], float | None]:
    def read(c: Checks) -> float | None:
        value = c.get(key)
        return None if value is None else float(value)

    return read


def _flag(read: Callable[[Checks], Any]) -> Callable[[Checks], float | None]:
    def as_rate(c: Checks) -> float | None:
        value = read(c)
        return None if value is None else float(bool(value))

    return as_rate


NUMBERS: tuple[tuple[str, Callable[[Checks], float | None]], ...] = (
    ("chars", _number("chars")),
    ("words", _number("words")),
    ("tokens", _number("tokens")),
)
RATES: tuple[tuple[str, Callable[[Checks], float | None]], ...] = (
    ("has_table", _flag(lambda c: c.get("md_tables", 0) > 0)),
    ("has_heading", _flag(lambda c: c.get("md_headings", 0) > 0)),
    ("has_list", _flag(lambda c: c.get("md_list_items", 0) > 0)),
    ("has_code_block", _flag(lambda c: c.get("md_code_fences", 0) > 0)),
    ("json_valid", _flag(lambda c: c.get("json_valid"))),
    ("schema_valid", _flag(lambda c: c.get("schema_valid"))),
    ("refusal", _flag(lambda c: c.get("refusal"))),
    ("tool_call", _flag(lambda c: c.get("tool_call") is not None)),
    ("cut_off", _flag(lambda c: c.get("cut_off"))),
)


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _row(
    check: str,
    kind: Kind,
    values: Sequence[tuple[UUID, float, float]],
) -> DriftRow:
    """One row from (case id, baseline value, candidate value) triples."""
    n = len(values)
    base = _mean([a for _, a, _ in values])
    cand = _mean([b for _, _, b in values])
    diffs = [b - a for _, a, b in values]
    scale = 100.0 if kind == "rate" else 1.0
    bounds = percentile_bootstrap(
        diffs, _mean, level=LEVEL, resamples=BOOTSTRAP_RESAMPLES, seed=BOOTSTRAP_SEED
    )
    low, high = (None, None) if bounds is None else (bounds[0] * scale, bounds[1] * scale)
    difference = (cand - base) * scale
    changed = [cid for cid, a, b in values if a != b]

    excludes_zero = low is not None and high is not None and (low > 0 or high < 0)
    if kind == "rate":
        up = sum(1 for _, a, b in values if b > a)
        big_enough = abs(difference) >= RATE_FLOOR_PP
        flagged = excludes_zero and big_enough and exact_sign_test(up, len(changed)) < ALPHA
    else:
        flagged = excludes_zero and abs(difference) >= LENGTH_FLOOR_SHARE * abs(base)
    return DriftRow(
        check=check,
        kind=kind,
        baseline=base * scale,
        candidate=cand * scale,
        difference=difference,
        ci_low=low,
        ci_high=high,
        flagged=flagged,
        n=n,
        case_ids_changed=changed if kind == "rate" else [],
    )


def _values(
    pairs: Sequence[tuple[UUID, Checks, Checks]],
    read: Callable[[Checks], float | None],
) -> list[tuple[UUID, float, float]]:
    out: list[tuple[UUID, float, float]] = []
    for case_id, a, b in pairs:
        va, vb = read(a), read(b)
        if va is not None and vb is not None:
            out.append((case_id, va, vb))
    return out


def _same_call(a: Any, b: Any) -> bool:
    return (
        isinstance(b, Mapping)
        and b.get("name") == a.get("name")
        and b.get("arg_keys") == a.get("arg_keys")
    )


def drift_rows(pairs: Sequence[tuple[UUID, Checks, Checks]]) -> list[DriftRow]:
    """Every check with at least one pair known on both sides, numbers first."""
    rows: list[DriftRow] = []
    for check, read in NUMBERS:
        if values := _values(pairs, read):
            rows.append(_row(check, "number", values))
    for check, read in RATES:
        if values := _values(pairs, read):
            rows.append(_row(check, "rate", values))

    other_tool = [
        (case_id, 0.0, 0.0 if _same_call(a["tool_call"], b.get("tool_call")) else 1.0)
        for case_id, a, b in pairs
        if isinstance(a.get("tool_call"), Mapping)
    ]
    if other_tool:
        rows.append(_row("tool_call_changed", "rate", other_tool))
    return rows

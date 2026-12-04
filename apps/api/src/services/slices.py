"""Where a swap changed: its paired cases split by category.

An overall ``safe`` can hide one category that broke. Each category (a slice)
gets its own counts and pass-rate difference; at MIN_PAIRED_CASES or more it
also gets an interval, made the same way as the swap's (services/
swap_verdict.py ``interval``), resampling only that slice's cases. No slice gets
a verdict: testing every slice against the tolerance would raise false alarms
by chance.

Categories are free text, so "Billing" and " billing" are one slice. Cases are
grouped ignoring case and spacing, and the slice takes the spelling of its first
case in snapshot order. Categories are read from the frozen snapshot, never the
live test case, so editing a case later does not move it.

Each slice's difference, weighted by its share of the paired cases, adds up to
the swap's difference.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .swap_verdict import MIN_PAIRED_CASES, interval


@dataclass(frozen=True)
class Slice:
    # None for the cases that have no category.
    name: str | None
    paired_cases: int
    to_fail: int
    to_pass: int
    baseline_pass_rate: float
    candidate_pass_rate: float
    # Percentage points, candidate minus baseline over this slice's cases.
    difference_pp: float
    ci_low_pp: float | None
    ci_high_pp: float | None
    zero_count_guard: bool
    # Below MIN_PAIRED_CASES: counts and the difference only, no interval.
    too_small: bool


def _key(category: str | None) -> str | None:
    text = " ".join((category or "").split())
    return text.casefold() if text else None


def case_slices(cases: Iterable[Mapping[str, Any]]) -> dict[str, str | None]:
    """Each frozen case's slice name, by case id (as a string).

    ``cases`` is a snapshot's case list, in position order. A case with no
    category, or only spaces, has the slice None.
    """
    spelling: dict[str, str] = {}
    out: dict[str, str | None] = {}
    for case in cases:
        category = case.get("category")
        key = _key(category)
        out[str(case["id"])] = (
            None if key is None else spelling.setdefault(key, " ".join(str(category).split()))
        )
    return out


def _slice(name: str | None, pairs: Sequence[tuple[bool, bool]], alpha: float) -> Slice:
    n = len(pairs)
    diffs = [int(cand) - int(base) for base, cand in pairs]
    low, high, guard = interval(diffs, alpha=alpha)
    return Slice(
        name=name,
        paired_cases=n,
        to_fail=diffs.count(-1),
        to_pass=diffs.count(1),
        baseline_pass_rate=sum(base for base, _ in pairs) / n,
        candidate_pass_rate=sum(cand for _, cand in pairs) / n,
        difference_pp=sum(diffs) / n * 100,
        ci_low_pp=None if low is None else low * 100,
        ci_high_pp=None if high is None else high * 100,
        zero_count_guard=guard,
        too_small=n < MIN_PAIRED_CASES,
    )


def slices(pairs: Sequence[tuple[str | None, bool, bool]], *, alpha: float) -> list[Slice]:
    """One row per slice from (slice name, baseline passed, candidate passed).

    Order: slices large enough for an interval first, so the top of the table is
    never a guess from three cases; within each group the largest drop first,
    then by name, with the uncategorized slice last.
    """
    groups: dict[str | None, list[tuple[bool, bool]]] = {}
    for name, base, cand in pairs:
        groups.setdefault(name, []).append((base, cand))
    rows = [_slice(name, group, alpha) for name, group in groups.items()]
    return sorted(
        rows,
        key=lambda s: (s.too_small, s.difference_pp, s.name is None, (s.name or "").casefold()),
    )

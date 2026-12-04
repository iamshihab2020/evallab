"""Snapshot content hashes: stable, content-only, sensitive to what the judge sees."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from src.services.snapshots import content_hash, snapshot_cases


def _case(position: int, text: str, category: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        position=position,
        input=text,
        expected_behavior=f"expect {text}",
        category=category,
    )


def test_cases_are_stored_in_position_order() -> None:
    stored = snapshot_cases([_case(2, "c"), _case(0, "a"), _case(1, "b")])
    assert [c["input"] for c in stored] == ["a", "b", "c"]
    assert set(stored[0]) == {"id", "position", "input", "expected_behavior", "category"}


def test_hash_ignores_row_ids() -> None:
    first = snapshot_cases([_case(0, "a"), _case(1, "b")])
    second = snapshot_cases([_case(0, "a"), _case(1, "b")])  # new ids
    assert first[0]["id"] != second[0]["id"]
    assert content_hash(first, None) == content_hash(second, None)


def test_hash_changes_with_content_order_category_and_context() -> None:
    base = snapshot_cases([_case(0, "a"), _case(1, "b")])
    digest = content_hash(base, "ctx")
    assert len(digest) == 64
    assert content_hash(snapshot_cases([_case(0, "a"), _case(1, "B")]), "ctx") != digest
    assert content_hash(snapshot_cases([_case(0, "b"), _case(1, "a")]), "ctx") != digest
    assert content_hash(snapshot_cases([_case(0, "a", "x"), _case(1, "b")]), "ctx") != digest
    assert content_hash(base, "other ctx") != digest


def test_empty_category_and_missing_context_hash_alike() -> None:
    plain = snapshot_cases([_case(0, "a")])
    blank = [{**plain[0], "category": ""}]
    assert content_hash(plain, None) == content_hash(blank, "")

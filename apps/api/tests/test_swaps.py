"""Swap routes: refusals, the stored result, and the runs a swap pins."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException

from src import models
from src.routes.runs import delete_run, retry_run_cases
from src.routes.swaps import create_swap
from src.schemas import SwapCreate

SNAPSHOT = uuid4()
RUBRIC = uuid4()


def _run(**changes: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "id": uuid4(),
        "status": "completed",
        "test_set_snapshot_id": SNAPSHOT,
        "judge_model": "judge-x",
        "judge_rubric_id": RUBRIC,
        "test_set_id": uuid4(),
        "origin": "imported",
        "config_hash": "h" * 64,
        "source_run_id": None,
    }
    base.update(changes)
    return SimpleNamespace(**base)


def _result(run_id: UUID, case_id: UUID, score: int | None, error: str | None = None) -> Any:
    return SimpleNamespace(run_id=run_id, test_case_id=case_id, judge_score=score, error=error)


class _SwapDb:
    def __init__(self, runs: list[Any], results: list[Any], case_ids: list[UUID]) -> None:
        self.runs = {r.id: r for r in runs}
        self.results = results
        self.snapshot = SimpleNamespace(
            cases=[{"id": str(c), "position": i} for i, c in enumerate(case_ids)]
        )
        self.added: list[Any] = []

    async def get(self, model: type, key: Any) -> Any:
        if model is models.Run:
            return self.runs.get(key)
        if model is models.TestSetSnapshot:
            return self.snapshot
        return None

    async def scalars(self, stmt: Any) -> Any:
        entity = stmt.column_descriptions[0]["entity"]
        values = (
            self.results if entity is models.CaseResult else [SimpleNamespace(id=RUBRIC, version=1)]
        )

        class _R:
            def all(self) -> list[Any]:
                return values

        return _R()

    async def execute(self, _stmt: Any) -> Any:
        class _Rows:
            def all(self) -> list[Any]:
                return []

        return _Rows()

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        return None

    async def refresh(self, obj: Any) -> None:
        obj.id = uuid4()
        obj.created_at = datetime.now(UTC)
        obj.report_hash = None


def _body(a: Any, b: Any, **changes: Any) -> SwapCreate:
    return SwapCreate(
        name="gpt-4o to gpt-5.1", baseline_run_id=a.id, candidate_run_id=b.id, **changes
    )


@pytest.mark.parametrize(
    ("changes", "status", "fragment"),
    [
        ({"status": "running"}, 409, "completed"),
        ({"test_set_snapshot_id": uuid4()}, 400, "different cases"),
        ({"judge_model": "judge-y"}, 400, "different models"),
        ({"judge_rubric_id": uuid4()}, 400, "rubric"),
    ],
)
@pytest.mark.asyncio
async def test_create_refuses_runs_that_cannot_be_paired(
    changes: dict[str, Any], status: int, fragment: str
) -> None:
    a, b = _run(), _run(**changes)
    db = _SwapDb([a, b], [], [])
    with pytest.raises(HTTPException) as exc:
        await create_swap(_body(a, b), db)  # type: ignore[arg-type]
    assert exc.value.status_code == status
    assert fragment in exc.value.detail
    assert db.added == []


@pytest.mark.asyncio
async def test_create_refuses_the_same_run_twice_and_a_missing_run() -> None:
    a = _run()
    with pytest.raises(HTTPException) as same:
        await create_swap(_body(a, a), _SwapDb([a], [], []))  # type: ignore[arg-type]
    assert same.value.status_code == 400
    with pytest.raises(HTTPException) as missing:
        await create_swap(_body(a, _run()), _SwapDb([a], [], []))  # type: ignore[arg-type]
    assert missing.value.status_code == 404


@pytest.mark.asyncio
async def test_create_stores_the_verdict_and_its_numbers() -> None:
    a, b = _run(), _run()
    cases = [uuid4() for _ in range(32)]
    results = []
    for i, cid in enumerate(cases):
        if i == 30:  # errored on the candidate side: left out and counted
            results += [_result(a.id, cid, 5), _result(b.id, cid, None, error="boom")]
        elif i == 31:  # only the baseline has it
            results.append(_result(a.id, cid, 5))
        elif i < 3:  # passed on baseline, failed on candidate
            results += [_result(a.id, cid, 4), _result(b.id, cid, 2)]
        elif i < 5:  # the reverse
            results += [_result(a.id, cid, 3), _result(b.id, cid, 5)]
        else:
            results += [_result(a.id, cid, 5), _result(b.id, cid, 4)]
    db = _SwapDb([a, b], results, cases)

    read = await create_swap(_body(a, b, tolerance_pp=5), db)  # type: ignore[arg-type]

    (swap,) = db.added
    assert swap.baseline_run_id == a.id and swap.candidate_run_id == b.id
    stored = swap.result
    assert stored["verdict"] == "not_enough_data"
    assert stored["paired_cases"] == 30
    assert stored["excluded_errored"] == 1
    assert stored["unpaired"] == 1
    assert stored["flips"] == {"to_pass": 2, "to_fail": 3}
    assert stored["difference_pp"] == pytest.approx(-100 / 30)
    assert stored["sign_test"]["reading"] == "inconclusive"
    assert any("only one run" in w for w in stored["warnings"])
    assert read.result.verdict == "not_enough_data"


@pytest.mark.asyncio
async def test_the_same_runs_give_the_same_result_twice() -> None:
    a, b = _run(), _run()
    cases = [uuid4() for _ in range(40)]
    results = [_result(a.id, c, 5) for c in cases] + [
        _result(b.id, c, 5 if i % 7 else 2) for i, c in enumerate(cases)
    ]
    first, second = _SwapDb([a, b], results, cases), _SwapDb([a, b], list(reversed(results)), cases)
    await create_swap(_body(a, b), first)  # type: ignore[arg-type]
    await create_swap(_body(a, b), second)  # type: ignore[arg-type]
    # Result rows arrive in any order; pairs follow the snapshot, so nothing moves.
    assert first.added[0].result == second.added[0].result


class _PinnedDb:
    """A run that a swap pins: delete and retry must both refuse."""

    def __init__(self, run: Any) -> None:
        self.run = run

    async def get(self, model: type, _key: Any) -> Any:
        return self.run if model is models.Run else None

    async def scalar(self, stmt: Any) -> Any:
        entity = stmt.column_descriptions[0]["entity"]
        return "gpt-4o to gpt-5.1" if entity is models.Swap else None


@pytest.mark.asyncio
async def test_a_run_a_swap_pins_cannot_be_deleted() -> None:
    with pytest.raises(HTTPException) as exc:
        await delete_run(uuid4(), _PinnedDb(_run()))  # type: ignore[arg-type]
    assert exc.value.status_code == 409
    assert "swap" in exc.value.detail


@pytest.mark.asyncio
async def test_a_run_a_swap_pins_cannot_be_retried() -> None:
    with pytest.raises(HTTPException) as exc:
        await retry_run_cases(uuid4(), BackgroundTasks(), _PinnedDb(_run()))  # type: ignore[arg-type]
    assert exc.value.status_code == 409
    assert "swap" in exc.value.detail

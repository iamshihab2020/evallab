"""Study route helpers and guards, tested without a database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from src import models
from src.routes.runs import delete_run
from src.routes.studies import (
    baseline_problem,
    pick_rejudges,
    rejudge_key,
    score_changed,
    study_raters,
)

BIG = "openai/gpt-oss-120b"
SMALL = "openai/gpt-oss-20b"
RUBRIC = uuid4()
T0 = datetime(2026, 12, 2, tzinfo=UTC)


def _run(**overrides: Any) -> Any:
    fields: dict[str, Any] = {
        "id": uuid4(),
        "test_set_id": uuid4(),
        "agent_id": uuid4(),
        "judge_model": BIG,
        "judge_rubric_id": RUBRIC,
        "source_run_id": None,
        "status": "completed",
        "started_at": T0,
        "completed_cases": 12,
        "errored_cases": 0,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def test_valid_baselines_have_no_problem() -> None:
    assert baseline_problem([_run(), _run()]) is None


def test_baselines_must_not_be_rejudges() -> None:
    problem = baseline_problem([_run(), _run(source_run_id=uuid4())])
    assert problem is not None and "is a re-judge" in problem


def test_baselines_must_share_a_judge_and_rubric() -> None:
    mixed_judges = baseline_problem([_run(), _run(judge_model=SMALL)])
    assert mixed_judges is not None and "different judges" in mixed_judges
    mixed_rubrics = baseline_problem([_run(), _run(judge_rubric_id=uuid4())])
    assert mixed_rubrics is not None and "different judge rubrics" in mixed_rubrics


def test_baselines_must_have_finished() -> None:
    problem = baseline_problem([_run(), _run(status="failed")])
    assert problem is not None and "must have finished" in problem


def test_baselines_need_one_run_per_test_set_and_agent() -> None:
    ts, agent = uuid4(), uuid4()
    problem = baseline_problem([_run(test_set_id=ts, agent_id=agent)] * 2)
    assert problem is not None and "one run per" in problem


def _rejudge(source: Any, **overrides: Any) -> Any:
    return _run(source_run_id=source.id, judge_model=SMALL, **overrides)


def test_pick_keeps_the_first_complete_rejudge() -> None:
    base = _run()
    first = _rejudge(base, started_at=T0)
    again = _rejudge(base, started_at=T0 + timedelta(hours=1))
    # Completed, but the quota ran out after three cases.
    cut_short = _rejudge(base, started_at=T0 + timedelta(hours=2), errored_cases=9)
    newest_failed = _rejudge(base, started_at=T0 + timedelta(hours=3), status="failed")
    chosen = pick_rejudges([again, newest_failed, cut_short, first], {base.id: base})
    assert chosen == {(base.id, SMALL): first}


def test_pick_prefers_a_complete_rejudge_to_an_earlier_partial_one() -> None:
    base = _run()
    partial = _rejudge(base, started_at=T0, errored_cases=4)
    complete = _rejudge(base, started_at=T0 + timedelta(hours=1))
    assert pick_rejudges([partial, complete], {base.id: base}) == {(base.id, SMALL): complete}


def test_pick_falls_back_to_an_unfinished_rejudge() -> None:
    base = _run()
    running = _rejudge(base, status="running")
    assert pick_rejudges([running], {base.id: base}) == {(base.id, SMALL): running}


def test_pick_skips_other_rubrics_and_other_sources() -> None:
    base, stranger = _run(), _run()
    other_rubric = _rejudge(base, judge_rubric_id=uuid4())
    not_in_study = _rejudge(stranger)
    assert pick_rejudges([other_rubric, not_in_study], {base.id: base}) == {}


def test_raters_are_ordered_baseline_others_repeat_human() -> None:
    raters = study_raters(BIG, [BIG, SMALL, SMALL])
    assert [(r.key, r.label, r.kind) for r in raters] == [
        (BIG, "gpt-oss-120b", "judge"),
        (SMALL, "gpt-oss-20b", "judge"),
        (f"{BIG} (repeat)", "gpt-oss-120b (repeat)", "judge"),
        ("human", "Human", "human"),
    ]
    assert rejudge_key(BIG, BIG) == f"{BIG} (repeat)"
    assert rejudge_key(SMALL, BIG) == SMALL


class _FakeDb:
    def __init__(self, run_id: UUID, study_name: str | None) -> None:
        self._run = SimpleNamespace(id=run_id, source_run_id=None)
        self._run_id = run_id
        self._study_name = study_name
        self.deleted: list[Any] = []

    async def get(self, model: type, key: Any) -> Any:
        return self._run if model is models.Run and key == self._run_id else None

    async def scalar(self, _stmt: Any) -> str | None:
        return self._study_name

    async def delete(self, obj: Any) -> None:
        self.deleted.append(obj)

    async def commit(self) -> None:
        return None


@pytest.mark.asyncio
async def test_delete_run_refuses_a_run_a_study_pins() -> None:
    run_id = uuid4()
    db = _FakeDb(run_id, "Judge study v1")
    with pytest.raises(HTTPException) as exc:
        await delete_run(run_id, db)  # type: ignore[arg-type]
    assert exc.value.status_code == 409
    assert "Judge study v1" in exc.value.detail
    assert db.deleted == []


@pytest.mark.asyncio
async def test_delete_run_outside_a_study_succeeds() -> None:
    run_id = uuid4()
    db = _FakeDb(run_id, None)
    await delete_run(run_id, db)  # type: ignore[arg-type]
    assert len(db.deleted) == 1


def test_any_gap_between_saves_counts_as_a_change() -> None:
    # First save only: one INSERT stamps both columns with the same now().
    assert not score_changed(T0, T0)
    # Changed within a second: the judge's score was already on screen.
    assert score_changed(T0, T0 + timedelta(milliseconds=865))
    # Two saves overlapped and the earlier one committed last.
    assert score_changed(T0, T0 - timedelta(milliseconds=342))

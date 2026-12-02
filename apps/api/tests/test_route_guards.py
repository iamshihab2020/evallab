"""Route-level guards that need no database: each fakes the few session calls used.

Covers the "Explain the difference" prompt snapshot (two versions of one agent
must yield two different prompts) and the 409s that replace foreign-key 500s
when deleting a test set or test case that runs depend on.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from fastapi import HTTPException

from src import models
from src.routes.runs import _prompt_snapshot
from src.routes.test_cases import delete_case
from src.routes.test_sets import delete_test_set


class _FakeDb:
    """Returns fixed objects from get() and a fixed count from scalar()."""

    def __init__(self, objects: dict[tuple[type, Any], Any], count: int = 0) -> None:
        self._objects = objects
        self._count = count
        self.deleted: list[Any] = []

    async def get(self, model: type, key: Any) -> Any:
        return self._objects.get((model, key))

    async def scalar(self, _stmt: Any) -> int:
        return self._count

    async def delete(self, obj: Any) -> None:
        self.deleted.append(obj)

    async def commit(self) -> None:
        return None


@pytest.mark.asyncio
async def test_prompt_snapshot_keeps_two_versions_of_one_agent_apart() -> None:
    agent_id, v1_id, v2_id = uuid4(), uuid4(), uuid4()
    # The same Agent object comes back for both runs, as SQLAlchemy's
    # identity map does. The old code mutated it and crashed on expunge.
    agent = SimpleNamespace(name="Support", system_prompt="live prompt")
    db = _FakeDb(
        {
            (models.Agent, agent_id): agent,
            (models.AgentVersion, v1_id): SimpleNamespace(version=1, system_prompt="prompt one"),
            (models.AgentVersion, v2_id): SimpleNamespace(version=2, system_prompt="prompt two"),
        },
    )
    run_a = SimpleNamespace(agent_id=agent_id, agent_version_id=v1_id)
    run_b = SimpleNamespace(agent_id=agent_id, agent_version_id=v2_id)

    a = await _prompt_snapshot(db, run_a)  # type: ignore[arg-type]
    b = await _prompt_snapshot(db, run_b)  # type: ignore[arg-type]

    assert a is not None and b is not None
    assert (a.name, a.system_prompt) == ("Support v1", "prompt one")
    assert (b.name, b.system_prompt) == ("Support v2", "prompt two")
    assert agent.system_prompt == "live prompt", "the live agent must not be mutated"


@pytest.mark.asyncio
async def test_delete_test_set_with_runs_is_a_409_not_a_500() -> None:
    ts_id = uuid4()
    db = _FakeDb({(models.TestSet, ts_id): object()}, count=2)

    with pytest.raises(HTTPException) as exc:
        await delete_test_set(ts_id, db)  # type: ignore[arg-type]

    assert exc.value.status_code == 409
    assert "2 run(s)" in exc.value.detail
    assert db.deleted == []


@pytest.mark.asyncio
async def test_delete_test_set_without_runs_succeeds() -> None:
    ts_id = uuid4()
    ts = object()
    db = _FakeDb({(models.TestSet, ts_id): ts}, count=0)

    await delete_test_set(ts_id, db)  # type: ignore[arg-type]

    assert db.deleted == [ts]


@pytest.mark.asyncio
async def test_delete_case_with_results_is_a_409_not_a_500() -> None:
    case_id = uuid4()
    db = _FakeDb({(models.TestCase, case_id): object()}, count=3)

    with pytest.raises(HTTPException) as exc:
        await delete_case(case_id, db)  # type: ignore[arg-type]

    assert exc.value.status_code == 409
    assert db.deleted == []


@pytest.mark.asyncio
async def test_retry_refuses_a_run_still_in_progress() -> None:
    from src.routes.runs import retry_run_cases

    run_id = uuid4()
    run = SimpleNamespace(status="running", judge_model="openai/gpt-oss-120b")
    db = _FakeDb({(models.Run, run_id): run})

    with pytest.raises(HTTPException) as exc:
        await retry_run_cases(run_id, None, db)  # type: ignore[arg-type]

    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_rejudge_refuses_a_run_that_is_not_completed() -> None:
    from src.routes.runs import rejudge_run
    from src.schemas import RunRejudge

    run_id = uuid4()
    db = _FakeDb({(models.Run, run_id): SimpleNamespace(status="failed")})

    with pytest.raises(HTTPException) as exc:
        await rejudge_run(run_id, RunRejudge(), None, db)  # type: ignore[arg-type]

    assert exc.value.status_code == 409

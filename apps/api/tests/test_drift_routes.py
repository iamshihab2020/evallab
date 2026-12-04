"""The drift route, and saving a test set's output schema."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from src import models, schemas
from src.routes.runs import drift_runs
from src.routes.test_sets import update_test_set
from src.services.checks import compute_checks

TABLE = "| a | b |\n|---|---|\n| 1 | 2 |"


def _run(**changes: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "id": uuid4(),
        "test_set_id": uuid4(),
        "status": "completed",
        "agent_version_id": uuid4(),
    }
    base.update(changes)
    return SimpleNamespace(**base)


def _result(run: Any, case_id: UUID, position: int, output: str | None, **kw: Any) -> Any:
    return SimpleNamespace(
        run_id=run.id,
        test_case_id=case_id,
        agent_output=output,
        agent_output_tokens=kw.get("tokens"),
        checks=kw.get("checks"),
        test_case=SimpleNamespace(position=position),
    )


class _Db:
    def __init__(self, runs: list[Any], results: list[Any], schema: Any = None) -> None:
        self.runs = {r.id: r for r in runs}
        self.results = results
        self.schema = schema

    async def get(self, model: type, key: Any) -> Any:
        if model is models.Run:
            return self.runs.get(key)
        if model is models.TestSet:
            return SimpleNamespace(output_schema=self.schema)
        if model is models.AgentVersion:
            return SimpleNamespace(max_tokens=100)
        return None

    async def scalars(self, _stmt: Any) -> Any:
        values = self.results

        class _R:
            def all(self) -> list[Any]:
                return values

        return _R()


def _thirty(a: Any, b: Any) -> list[Any]:
    """30 cases; the candidate adds a table to 20. No checks stored on any row."""
    results = []
    for i in range(30):
        cid = uuid4()
        results.append(_result(a, cid, i, "Plain answer.", tokens=10))
        results.append(_result(b, cid, i, TABLE if i < 20 else "Plain answer.", tokens=100))
    return results


@pytest.mark.asyncio
async def test_drift_computes_missing_checks_on_read() -> None:
    a = _run()
    b = _run(test_set_id=a.test_set_id)
    report = await drift_runs(a.id, b.id, _Db([a, b], _thirty(a, b)))  # type: ignore[arg-type]

    assert report.paired_cases == 30
    assert report.has_schema is False
    rows = {r.check: r for r in report.rows}
    assert rows["has_table"].flagged is True
    assert len(rows["has_table"].case_ids_changed) == 20
    # 100 tokens of a 100-token limit: every candidate output was cut off.
    assert rows["cut_off"].candidate == 100
    assert rows["tokens"].difference == 90


@pytest.mark.asyncio
async def test_drift_uses_fresh_stored_checks_and_skips_cases_without_output() -> None:
    a = _run()
    b = _run(test_set_id=a.test_set_id)
    results = _thirty(a, b)
    # A stored, fresh value wins over the text: the row says 5,000 characters.
    stored = compute_checks("x" * 5000, tokens=None, max_tokens=None, schema=None)
    results[1].checks = stored
    # The agent errored on one side of another case: no output, not paired.
    results[3].agent_output = None
    report = await drift_runs(a.id, b.id, _Db([a, b], results))  # type: ignore[arg-type]

    assert report.paired_cases == 29
    chars = {r.check: r for r in report.rows}["chars"]
    assert chars.candidate > 150


@pytest.mark.asyncio
async def test_drift_checks_against_the_test_sets_schema() -> None:
    a = _run()
    b = _run(test_set_id=a.test_set_id)
    results = []
    for i in range(12):
        cid = uuid4()
        results.append(_result(a, cid, i, '{"answer": "yes"}'))
        results.append(_result(b, cid, i, '{"reply": "yes"}'))
    db = _Db([a, b], results, schema={"type": "object", "required": ["answer"]})
    report = await drift_runs(a.id, b.id, db)  # type: ignore[arg-type]

    assert report.has_schema is True
    row = {r.check: r for r in report.rows}["schema_valid"]
    assert (row.baseline, row.candidate) == (100, 0)
    assert row.flagged is True


@pytest.mark.parametrize(
    ("changes", "status"),
    [({"test_set_id": uuid4()}, 400), ({"status": "running"}, 409)],
)
@pytest.mark.asyncio
async def test_drift_refuses_runs_that_cannot_be_compared(
    changes: dict[str, Any], status: int
) -> None:
    a = _run()
    b = _run(**{"test_set_id": a.test_set_id, **changes})
    with pytest.raises(HTTPException) as exc:
        await drift_runs(a.id, b.id, _Db([a, b], []))  # type: ignore[arg-type]
    assert exc.value.status_code == status
    with pytest.raises(HTTPException) as missing:
        await drift_runs(a.id, uuid4(), _Db([a], []))  # type: ignore[arg-type]
    assert missing.value.status_code == 404


# --- the output schema on a test set -------------------------------------------


class _TestSetDb:
    def __init__(self) -> None:
        now = datetime.now(UTC)
        self.ts = SimpleNamespace(
            id=uuid4(),
            name="Support",
            description=None,
            domain_context=None,
            output_schema={"type": "object"},
            created_at=now,
            updated_at=now,
        )

    async def get(self, _model: type, _key: Any) -> Any:
        return self.ts

    async def commit(self) -> None:
        return None

    async def refresh(self, _obj: Any) -> None:
        return None

    async def scalar(self, _stmt: Any) -> int:
        return 3


@pytest.mark.asyncio
async def test_a_schema_is_kept_when_left_out_and_removed_when_null() -> None:
    db = _TestSetDb()
    kept = await update_test_set(db.ts.id, schemas.TestSetUpdate(name="Renamed"), db)  # type: ignore[arg-type]
    assert kept.output_schema == {"type": "object"}

    removed = await update_test_set(
        db.ts.id,
        schemas.TestSetUpdate.model_validate({"output_schema": None}),
        db,  # type: ignore[arg-type]
    )
    assert removed.output_schema is None

    saved = await update_test_set(
        db.ts.id,
        schemas.TestSetUpdate(output_schema={"type": "array", "items": {"type": "string"}}),
        db,  # type: ignore[arg-type]
    )
    assert saved.output_schema == {"type": "array", "items": {"type": "string"}}


@pytest.mark.asyncio
async def test_an_unsupported_schema_keyword_is_refused() -> None:
    db = _TestSetDb()
    with pytest.raises(HTTPException) as exc:
        await update_test_set(
            db.ts.id,
            schemas.TestSetUpdate(output_schema={"type": "string", "pattern": "^x"}),
            db,  # type: ignore[arg-type]
        )
    assert exc.value.status_code == 400
    assert '"pattern"' in exc.value.detail
    assert db.ts.output_schema == {"type": "object"}

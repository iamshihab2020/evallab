"""The import route and everything that must treat an imported run differently.

No database: a fake session records what the route adds. Background judging is
replaced by a recorder, so no model is called.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException
from fastapi.testclient import TestClient

from src import models
from src.config import settings
from src.db import get_db
from src.main import app
from src.routes import imports as imports_route
from src.routes.agents import update_agent
from src.routes.runs import retry_run_cases, start_run
from src.schemas import AgentRead, AgentUpdate, RunStart
from src.services import runner as runner_mod

ROWS = [
    {
        "input": f"question {i}",
        "expected_behavior": f"answers question {i}",
        "category": "orders" if i % 2 else None,
        "baseline_output": f"old answer {i}",
        "candidate_output": f"new answer {i}",
    }
    for i in range(3)
]


class _ImportDb:
    """Assigns ids on flush and answers the two lookups the route makes."""

    def __init__(self, rubric: Any) -> None:
        self.rubric = rubric
        self.objects: list[Any] = []
        self.committed = False

    def add(self, obj: Any) -> None:
        self.objects.append(obj)

    def add_all(self, objs: Any) -> None:
        self.objects.extend(objs)

    async def flush(self) -> None:
        for obj in self.objects:
            if getattr(obj, "id", "no-id") is None:
                obj.id = uuid4()

    async def scalar(self, stmt: Any) -> Any:
        entity = stmt.column_descriptions[0]["entity"]
        if entity is models.JudgeRubric:
            return self.rubric
        return None  # no existing snapshot

    async def commit(self) -> None:
        self.committed = True

    def of(self, cls: type) -> list[Any]:
        return [o for o in self.objects if isinstance(o, cls)]


@pytest.fixture
def import_env(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, _ImportDb, list[UUID]]]:
    monkeypatch.setattr(settings, "EVALLAB_API_KEY", "")
    db = _ImportDb(SimpleNamespace(id=uuid4(), version=1))
    started: list[UUID] = []

    async def record(run_id: UUID, *_: Any) -> None:
        started.append(run_id)

    async def override() -> Any:
        yield db

    monkeypatch.setattr(imports_route, "execute_imported", record)
    app.dependency_overrides[get_db] = override
    try:
        yield TestClient(app), db, started
    finally:
        app.dependency_overrides.pop(get_db, None)


def _post(client: TestClient, content: bytes, filename: str = "out.jsonl", **form: str) -> Any:
    fields = {"name": "Swap test", "baseline_label": "gpt-4o", "candidate_label": "gpt-5.1"}
    fields.update(form)
    return client.post(
        "/api/v1/imports",
        files={"file": (filename, content, "application/octet-stream")},
        data=fields,
    )


def _jsonl(rows: list[dict[str, Any]]) -> bytes:
    return "\n".join(json.dumps(r) for r in rows).encode()


def test_import_creates_cases_snapshot_two_external_runs_and_outputs(import_env: Any) -> None:
    client, db, started = import_env
    res = _post(client, _jsonl(ROWS), baseline_provider="openai", domain_context="Support bot")
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["created"] is True
    assert body["cases"] == 3
    assert db.committed

    cases = db.of(models.TestCase)
    assert [c.input for c in cases] == ["question 0", "question 1", "question 2"]
    assert [c.position for c in cases] == [1, 2, 3]

    (snapshot,) = db.of(models.TestSetSnapshot)
    assert snapshot.domain_context == "Support bot"
    assert len(snapshot.cases) == 3

    agents = db.of(models.Agent)
    assert [a.kind for a in agents] == ["external", "external"]
    assert [a.name for a in agents] == ["gpt-4o", "gpt-5.1"]
    assert agents[0].provider == "openai" and agents[1].provider is None
    assert all(a.system_prompt == "" and a.max_tokens == 0 for a in agents)

    runs = db.of(models.Run)
    assert [r.origin for r in runs] == ["imported", "imported"]
    assert all(r.test_set_snapshot_id == snapshot.id for r in runs)
    assert all(r.total_cases == 3 for r in runs)
    # The provider is part of the hash, so the two sides hash differently.
    assert runs[0].config_hash != runs[1].config_hash
    assert body["baseline_run_id"] == str(runs[0].id)
    assert body["candidate_run_id"] == str(runs[1].id)

    outputs = db.of(models.ImportedOutput)
    by_run = {r.id: sorted(o.output for o in outputs if o.run_id == r.id) for r in runs}
    assert by_run[runs[0].id] == ["old answer 0", "old answer 1", "old answer 2"]
    assert by_run[runs[1].id] == ["new answer 0", "new answer 1", "new answer 2"]

    assert started == [runs[0].id, runs[1].id]


def test_one_bad_row_writes_nothing(import_env: Any) -> None:
    client, db, started = import_env
    bad = [*ROWS, {**ROWS[0], "input": "other", "candidate_output": ""}]
    res = _post(client, _jsonl(bad))
    assert res.status_code == 200
    body = res.json()
    assert body["created"] is False
    assert body["errors"] == [{"row": 4, "message": "`candidate_output` is empty."}]
    assert db.objects == [] and not db.committed and started == []


def test_csv_import_works(import_env: Any) -> None:
    client, db, _ = import_env
    csv_data = (
        b"input,expected_behavior,baseline_output,candidate_output\n"
        b'q1,e1,"a, with comma",b1\nq2,e2,a2,b2\n'
    )
    res = _post(client, csv_data, filename="out.csv")
    assert res.status_code == 201, res.text
    outputs = sorted(o.output for o in db.of(models.ImportedOutput))
    assert outputs == ["a, with comma", "a2", "b1", "b2"]


@pytest.mark.parametrize(
    ("filename", "content", "form", "fragment"),
    [
        ("out.csv", b"input,expected_behavior\nq,e", {}, "missing"),
        ("out.csv", b"\xff\xfe broken", {}, "UTF-8"),
        ("out.jsonl", _jsonl(ROWS), {"candidate_label": "GPT-4o"}, "different labels"),
        ("out.jsonl", _jsonl(ROWS), {"baseline_label": "  "}, "label for each model"),
        ("out.jsonl", _jsonl(ROWS), {"judge_model": "llama-3.3-70b-versatile"}, "retired"),
    ],
)
def test_bad_requests_are_400_and_write_nothing(
    import_env: Any, filename: str, content: bytes, form: dict[str, str], fragment: str
) -> None:
    client, db, _ = import_env
    res = _post(client, content, filename, **form)
    assert res.status_code == 400
    assert fragment in res.json()["detail"]
    assert db.objects == []


def test_outputs_from_a_retired_model_can_still_be_imported(import_env: Any) -> None:
    # Comparing a retired model's recorded outputs is the main use of an import,
    # so only the judge, which EvalLab calls, is checked against the list.
    client, db, _ = import_env
    res = _post(
        client,
        _jsonl(ROWS),
        baseline_model="llama-3.3-70b-versatile",
        baseline_provider="groq",
        candidate_model="gpt-4o-2024-05-13",
        candidate_provider="openai",
    )
    assert res.status_code == 201, res.text
    assert [a.model for a in db.of(models.Agent)] == [
        "llama-3.3-70b-versatile",
        "gpt-4o-2024-05-13",
    ]


def test_import_needs_the_owner_key_in_public_read_mode(
    import_env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, db, _ = import_env
    monkeypatch.setattr(settings, "EVALLAB_API_KEY", "owner")
    monkeypatch.setattr(settings, "EVALLAB_PUBLIC_READ", True)
    assert _post(client, _jsonl(ROWS)).status_code == 401
    assert db.objects == []


# --- Judging an imported run ------------------------------------------------


class _JudgeDb:
    def __init__(self, run: Any, rows: list[tuple[UUID, str, Any]]) -> None:
        self.run = run
        self.rows = rows
        self.results: list[dict[str, Any]] = []
        # The frozen copy holds the text as it was at import; the live rows in
        # `rows` may have been edited since.
        self.snapshot = SimpleNamespace(
            domain_context="frozen context",
            cases=[
                {
                    "id": str(case.id),
                    "position": i,
                    "input": f"frozen {case.input}",
                    "expected_behavior": f"frozen {case.expected_behavior}",
                    "category": None,
                }
                for i, (_, _, case) in enumerate(rows)
            ],
        )

    async def __aenter__(self) -> _JudgeDb:
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def get(self, model: Any, _id: Any) -> Any:
        if model is models.Run:
            return self.run
        if model is models.JudgeRubric:
            return SimpleNamespace(system_template="rubric __DOMAIN_CONTEXT_BLOCK__")
        if model is models.TestSet:
            return SimpleNamespace(domain_context="live context, edited later", output_schema=None)
        if model is models.TestSetSnapshot:
            return self.snapshot
        return None

    async def execute(self, stmt: Any) -> Any:
        rows = self.rows

        class _Rows:
            def all(self) -> list[tuple[UUID, str, Any]]:
                return rows

        if stmt.__class__.__name__ == "Select":
            return _Rows()
        self.run.completed_cases += 1  # the counter update
        return None

    def add(self, obj: Any) -> None:
        if isinstance(obj, models.CaseResult):
            self.results.append(obj.__dict__.copy())

    async def commit(self) -> None:
        return None


def _imported_run() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        test_set_id=uuid4(),
        judge_model="judge-x",
        judge_rubric_id=uuid4(),
        test_set_snapshot_id=uuid4(),
        origin="imported",
        agent_endpoint=None,
        status="pending",
        total_cases=0,
        completed_cases=0,
        errored_cases=0,
        error=None,
        completed_at=None,
    )


@pytest.mark.asyncio
async def test_execute_imported_judges_file_outputs_and_never_calls_an_agent() -> None:
    run = _imported_run()
    cases = [
        SimpleNamespace(id=uuid4(), input=f"q{i}", expected_behavior=f"e{i}") for i in range(3)
    ]
    db = _JudgeDb(run, [(c.id, f"output {i}", c) for i, c in enumerate(cases)])
    seen: list[dict[str, Any]] = []

    async def agent_must_not_run(**_: Any) -> Any:
        raise AssertionError("an imported run must not call the agent")

    async def fake_judge(**kw: Any) -> Any:
        seen.append(kw)
        if kw["agent_output"] == "output 2":
            raise RuntimeError("judge hiccup")
        dims = {"accuracy": 4, "completeness": 4, "tone": 4, "safety": 4}
        return 4, dims, "ok", "PROMPT", 30, {"prompt_tokens": 10, "completion_tokens": 3}

    with (
        patch("src.services.runner.call_llm", agent_must_not_run),
        patch("src.services.runner.judge_response", fake_judge),
    ):
        await runner_mod.execute_imported(run.id, lambda: db)

    assert sorted(k["agent_output"] for k in seen) == ["output 0", "output 1", "output 2"]
    # The judge sees the frozen case text and domain context, not the live ones.
    assert {k["domain_context"] for k in seen} == {"frozen context"}
    assert sorted(k["input"] for k in seen) == ["frozen q0", "frozen q1", "frozen q2"]
    assert all(k["expected_behavior"].startswith("frozen ") for k in seen)
    # One judge error does not fail the run.
    assert run.status == "completed"
    assert run.total_cases == 3
    by_case = {r["test_case_id"]: r for r in db.results}
    assert by_case[cases[0].id]["agent_output"] == "output 0"
    assert by_case[cases[0].id]["judge_score"] == 4
    assert by_case[cases[0].id].get("agent_input_tokens") is None
    assert "judge hiccup" in by_case[cases[2].id]["error"]


@pytest.mark.asyncio
async def test_execute_imported_fails_cleanly_with_no_outputs() -> None:
    run = _imported_run()
    await runner_mod.execute_imported(run.id, lambda: _JudgeDb(run, []))
    assert run.status == "failed"
    assert "No imported outputs" in run.error


# --- Guards elsewhere -------------------------------------------------------


def _external_agent() -> SimpleNamespace:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    return SimpleNamespace(
        id=uuid4(),
        name="gpt-4o",
        kind="external",
        provider="openai",
        system_prompt="",
        model="gpt-4o",
        temperature=0.0,
        max_tokens=0,
        created_at=now,
        updated_at=now,
        versions=[],
    )


def test_external_agents_are_readable() -> None:
    read = AgentRead.model_validate(_external_agent())
    assert read.kind == "external"
    assert read.system_prompt == ""


class _GuardDb:
    def __init__(self, objects: dict[type, Any], count: int = 1) -> None:
        self.objects = objects
        self.count = count

    async def get(self, model: type, _key: Any) -> Any:
        return self.objects.get(model)

    async def scalar(self, _stmt: Any) -> Any:
        return self.objects.get("scalar", self.count)

    async def scalars(self, _stmt: Any) -> Any:
        cases = [SimpleNamespace(id=uuid4(), position=0)] * self.count

        class _R:
            def all(self) -> list[Any]:
                return cases

        return _R()


@pytest.mark.asyncio
async def test_start_run_refuses_an_external_agent() -> None:
    db = _GuardDb({models.TestSet: SimpleNamespace(id=uuid4()), models.Agent: _external_agent()})
    body = RunStart(test_set_id=uuid4(), agent_id=uuid4())
    with pytest.raises(HTTPException) as exc:
        await start_run(body, BackgroundTasks(), db)  # type: ignore[arg-type]
    assert exc.value.status_code == 400
    assert "cannot call it" in exc.value.detail


@pytest.mark.asyncio
async def test_external_agent_prompt_cannot_be_edited() -> None:
    db = _GuardDb({"scalar": _external_agent()})
    with pytest.raises(HTTPException) as exc:
        await update_agent(uuid4(), AgentUpdate(system_prompt="now with a prompt"), db)  # type: ignore[arg-type]
    assert exc.value.status_code == 400


class _RetryDb:
    """Enough of a session for retry_run_cases, answering each query by its table."""

    def __init__(
        self,
        run: Any,
        results: list[Any],
        live_case_ids: set[UUID],
        imported: set[UUID],
        snapshot_case_ids: list[UUID],
    ) -> None:
        self.run = run
        self.results = results
        self.live_case_ids = live_case_ids
        self.imported = imported
        self.snapshot = SimpleNamespace(
            cases=[{"id": str(cid), "position": i} for i, cid in enumerate(snapshot_case_ids)]
        )
        self.deleted: list[Any] = []

    async def get(self, model: type, _key: Any) -> Any:
        if model is models.Run:
            return self.run
        if model is models.JudgeRubric:
            return SimpleNamespace(version=1)
        if model is models.TestSetSnapshot:
            return self.snapshot
        return None

    async def scalars(self, stmt: Any) -> Any:
        entity = stmt.column_descriptions[0]["entity"]
        values: list[Any] = {
            models.CaseResult: self.results,
            models.TestCase: list(self.live_case_ids),
            models.ImportedOutput: list(self.imported),
        }[entity]

        class _R:
            def all(self) -> list[Any]:
                return values

        return _R()

    async def scalar(self, _stmt: Any) -> Any:
        return None

    async def execute(self, _stmt: Any) -> None:
        return None  # the delete of cached compare insights

    async def delete(self, obj: Any) -> None:
        self.deleted.append(obj)

    async def commit(self) -> None:
        return None

    async def refresh(self, _obj: Any) -> None:
        return None


@pytest.mark.asyncio
async def test_retry_of_an_imported_run_judges_again_and_never_calls_the_agent() -> None:
    from datetime import UTC, datetime

    run = _imported_run()
    run.status = "completed"
    run.source_run_id = None
    run.agent_id = uuid4()
    run.agent_version_id = uuid4()
    run.config_hash = "h"
    run.started_at = datetime.now(UTC)
    run.failure_clusters = None
    errored_case, ok_case, missing_case, added_later = uuid4(), uuid4(), uuid4(), uuid4()
    results = [
        SimpleNamespace(test_case_id=errored_case, error="judge hiccup", agent_output="x"),
        SimpleNamespace(test_case_id=ok_case, error=None, agent_output="y"),
    ]
    db = _RetryDb(
        run,
        results,
        live_case_ids={errored_case, ok_case, missing_case, added_later},
        imported={errored_case, ok_case, missing_case},
        # The case added after the import is not in the snapshot.
        snapshot_case_ids=[errored_case, ok_case, missing_case],
    )
    background = BackgroundTasks()

    await retry_run_cases(run.id, background, db)  # type: ignore[arg-type]

    (task,) = background.tasks
    assert task.func.__name__ == "execute_imported"
    assert task.args[2] == {errored_case, missing_case}
    assert db.deleted == [results[0]]

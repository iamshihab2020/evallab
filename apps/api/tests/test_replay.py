"""Replay through a custom endpoint: the vault, the route checks and the key.

The key must reach the model server and nothing else: not the database, not a
response, not a log, and not memory once the run has ended.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

from src import models
from src.config import settings
from src.main import app
from src.routes.runs import _endpoint, _retry_endpoint, replay_run
from src.schemas import EndpointIn, RunReplay
from src.services import keyvault
from src.services import runner as runner_mod
from src.services.endpoints import Endpoint
from src.services.manifest import RunConfig, compute_config_hash
from src.services.stats import compute_stats
from tests.test_runner import _FakeRun, _FakeSession, _FakeTestSet

KEY = "sk-replay-test-key-0123456789"
LOCAL = "http://localhost:11434/v1"


@pytest.fixture
def local_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    """Endpoints on, private allowed: a local model server, no DNS needed."""
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_ENDPOINTS", True)
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_ENDPOINTS", True)


@pytest.fixture(autouse=True)
def _empty_vault() -> Any:
    yield
    assert keyvault.held() == 0, "a test left a key in the vault"


def _endpoint_in(base_url: str = LOCAL) -> EndpointIn:
    return EndpointIn(base_url=base_url, api_key=SecretStr(KEY), rpm=30)


def _judge() -> Any:
    async def judge(**_: Any) -> Any:
        dims = {"accuracy": 4, "completeness": 4, "tone": 4, "safety": 4}
        return 4, dims, "ok", "PROMPT", 20, {"prompt_tokens": 9, "completion_tokens": 3}

    return judge


def _endpoint_run() -> tuple[_FakeRun, _FakeSession]:
    run = _FakeRun(uuid4())
    run.agent_endpoint = LOCAL
    return run, _FakeSession(run, _FakeTestSet(n=3))


# --- the runner -------------------------------------------------------------


async def test_the_runner_calls_the_endpoint_and_drops_the_key(local_endpoints: None) -> None:
    run, session = _endpoint_run()
    keyvault.put(run.id, Endpoint(base_url=LOCAL, api_key=KEY))
    seen: list[Endpoint | None] = []

    async def agent(**kw: Any) -> Any:
        seen.append(kw["endpoint"])
        return "out", 40, {"prompt_tokens": 5, "completion_tokens": 2}

    with (
        patch("src.services.runner.call_llm", agent),
        patch("src.services.runner.judge_response", _judge()),
    ):
        await runner_mod.execute_run(run.id, lambda: session)

    assert run.status == "completed"
    assert [e.base_url if e else None for e in seen] == [LOCAL] * 3
    assert keyvault.get(run.id) is None


async def test_a_key_echoed_in_an_error_is_not_stored(local_endpoints: None) -> None:
    run, session = _endpoint_run()
    keyvault.put(run.id, Endpoint(base_url=LOCAL, api_key=KEY))

    async def agent(**_: Any) -> Any:
        raise RuntimeError(f"401 Unauthorized: invalid key {KEY}")

    with (
        patch("src.services.runner.call_llm", agent),
        patch("src.services.runner.judge_response", _judge()),
    ):
        await runner_mod.execute_run(run.id, lambda: session)

    # Every case errored, so the run failed, and the key went with it.
    assert run.status == "failed"
    assert keyvault.get(run.id) is None
    stored = [cr["error"] for cr in session.added_case_results] + [run.error]
    assert all(KEY not in e and "[key]" in e for e in stored)


async def test_the_key_is_dropped_when_the_runner_raises(local_endpoints: None) -> None:
    run, session = _endpoint_run()
    keyvault.put(run.id, Endpoint(base_url=LOCAL, api_key=KEY))

    async def broken_get(*_: Any) -> Any:
        raise RuntimeError("database went away")

    session.get = broken_get  # type: ignore[method-assign]
    await runner_mod.execute_run(run.id, lambda: session)
    assert keyvault.get(run.id) is None


async def test_a_run_whose_key_is_gone_fails_without_calling_anything(
    local_endpoints: None,
) -> None:
    run, session = _endpoint_run()

    async def must_not_run(**_: Any) -> Any:
        raise AssertionError("no call without the key")

    with patch("src.services.runner.call_llm", must_not_run):
        await runner_mod.execute_run(run.id, lambda: session)
    assert run.status == "failed"
    assert run.error is not None and "no longer held" in run.error


async def test_the_address_is_checked_again_when_the_run_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Allowed when the request came in, refused by the time the run starts.
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_ENDPOINTS", False)
    run, session = _endpoint_run()
    keyvault.put(run.id, Endpoint(base_url=LOCAL, api_key=KEY))

    async def must_not_run(**_: Any) -> Any:
        raise AssertionError("a refused address is never called")

    with patch("src.services.runner.call_llm", must_not_run):
        await runner_mod.execute_run(run.id, lambda: session)
    assert run.status == "failed"
    assert run.error is not None and "turned off" in run.error
    assert keyvault.get(run.id) is None


# --- the route checks -------------------------------------------------------


async def test_an_endpoint_is_refused_while_endpoints_are_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_ENDPOINTS", False)
    with pytest.raises(HTTPException) as exc:
        await _endpoint(_endpoint_in("https://api.example.com/v1"))
    assert exc.value.status_code == 400
    assert "ALLOW_CUSTOM_ENDPOINTS" in exc.value.detail


async def test_a_bad_address_is_a_400_naming_the_rule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_ENDPOINTS", True)
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_ENDPOINTS", False)
    for url, rule in (
        ("http://api.example.com/v1", "https"),
        ("https://127.0.0.1/v1", "loopback"),
        ("https://169.254.169.254/latest", "link-local"),
    ):
        with pytest.raises(HTTPException) as exc:
            await _endpoint(_endpoint_in(url))
        assert exc.value.status_code == 400 and rule in exc.value.detail
        assert KEY not in exc.value.detail


def _stored_run(origin: str, agent_endpoint: str | None) -> Any:
    return SimpleNamespace(origin=origin, agent_endpoint=agent_endpoint)


async def test_a_retry_of_an_endpoint_run_needs_the_key_again(local_endpoints: None) -> None:
    run = _stored_run("executed", LOCAL)
    with pytest.raises(HTTPException) as exc:
        await _retry_endpoint(run, None)
    assert exc.value.status_code == 400 and "give it again" in exc.value.detail

    with pytest.raises(HTTPException) as exc:
        await _retry_endpoint(run, _endpoint_in("http://localhost:8000/v1"))
    assert exc.value.status_code == 400 and "own address" in exc.value.detail

    endpoint = await _retry_endpoint(run, _endpoint_in(LOCAL + "/"))
    assert endpoint is not None and endpoint.base_url == LOCAL and endpoint.api_key == KEY


@pytest.mark.parametrize(
    ("origin", "agent_endpoint"),
    [("executed", None), ("rejudged", LOCAL), ("imported", None)],
)
async def test_an_endpoint_is_refused_where_the_run_takes_none(
    local_endpoints: None, origin: str, agent_endpoint: str | None
) -> None:
    run = _stored_run(origin, agent_endpoint)
    with pytest.raises(HTTPException) as exc:
        await _retry_endpoint(run, _endpoint_in())
    assert exc.value.status_code == 400
    # And without one, the retry goes ahead as before.
    assert await _retry_endpoint(run, None) is None


# --- the replay route -------------------------------------------------------


class _ReplayDb:
    """Holds the imported run and its rubric; records what the route adds."""

    def __init__(self, source: Any) -> None:
        self.source = source
        self.rubric = SimpleNamespace(id=source.judge_rubric_id, version=2)
        self.added: list[Any] = []

    async def get(self, model: Any, key: Any) -> Any:
        if model is models.Run and key == self.source.id:
            return self.source
        if model is models.JudgeRubric:
            return self.rubric
        for obj in self.added:
            if isinstance(obj, model) and obj.id == key:
                return obj
        return None

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        for obj in self.added:
            if obj.id is None:
                obj.id = uuid4()

    async def commit(self) -> None:
        await self.flush()

    async def refresh(self, obj: Any) -> None:
        # What the database fills in on insert.
        if isinstance(obj, models.Run):
            obj.started_at = datetime.now(UTC)
            obj.origin = obj.origin or "executed"
            obj.total_cases = obj.completed_cases = obj.errored_cases = 0


def _imported_source() -> Any:
    return SimpleNamespace(
        id=uuid4(),
        origin="imported",
        test_set_id=uuid4(),
        test_set_snapshot_id=uuid4(),
        judge_model="openai/gpt-oss-120b",
        judge_rubric_id=uuid4(),
    )


def _replay_body(endpoint: EndpointIn | None) -> RunReplay:
    return RunReplay(
        system_prompt="You answer SMS support questions.",
        model="llama3.2:3b",
        temperature=0.2,
        max_tokens=300,
        endpoint=endpoint,
    )


async def test_a_replay_pins_the_imported_runs_cases_judge_and_rubric(
    local_endpoints: None,
) -> None:
    source = _imported_source()
    db = _ReplayDb(source)
    background = BackgroundTasks()

    read = await replay_run(source.id, _replay_body(_endpoint_in()), background, db)  # type: ignore[arg-type]

    try:
        [agent] = [o for o in db.added if isinstance(o, models.Agent)]
        [version] = [o for o in db.added if isinstance(o, models.AgentVersion)]
        [run] = [o for o in db.added if isinstance(o, models.Run)]
        assert (agent.name, agent.model, agent.max_tokens) == ("llama3.2:3b", "llama3.2:3b", 300)
        assert version.agent_id == agent.id and version.version == 1
        # Same frozen cases, judge and rubric as the baseline: the two can form a swap.
        assert run.test_set_snapshot_id == source.test_set_snapshot_id
        assert (run.judge_model, run.judge_rubric_id) == (
            source.judge_model,
            source.judge_rubric_id,
        )
        assert run.agent_endpoint == LOCAL
        assert run.config_hash == compute_config_hash(
            RunConfig(
                provider="custom:localhost:11434",
                model="llama3.2:3b",
                temperature=0.2,
                max_tokens=300,
                agent_version_id=version.id,
                judge_provider="groq",
                judge_model=source.judge_model,
                judge_rubric_id=source.judge_rubric_id,
                test_set_id=source.test_set_id,
                test_set_snapshot_id=source.test_set_snapshot_id,
            )
        )
        # The key is held for the run, and only there.
        held = keyvault.get(run.id)
        assert held is not None and held.api_key == KEY
        assert all(KEY not in repr(vars(o)) for o in db.added)
        assert KEY not in read.model_dump_json()
        assert read.agent_endpoint == LOCAL
        [task] = background.tasks
        assert task.func is runner_mod.execute_run
        assert task.args[0] == run.id and KEY not in repr(task.args)
    finally:
        keyvault.drop(read.id)


async def test_a_replay_without_an_endpoint_runs_on_groq() -> None:
    source = _imported_source()
    db = _ReplayDb(source)
    body = _replay_body(None)
    body.model = "openai/gpt-oss-20b"
    read = await replay_run(source.id, body, BackgroundTasks(), db)  # type: ignore[arg-type]
    assert read.agent_endpoint is None
    assert keyvault.get(read.id) is None


async def test_a_run_evallab_called_can_be_replayed_on_its_frozen_cases() -> None:
    # The retirement watch replays an agent's latest run against the replacement,
    # and that run is often one EvalLab called itself.
    source = _imported_source()
    source.origin = "executed"
    db = _ReplayDb(source)
    body = _replay_body(None)
    body.model = "openai/gpt-oss-20b"
    read = await replay_run(source.id, body, BackgroundTasks(), db)  # type: ignore[arg-type]
    [run] = [o for o in db.added if isinstance(o, models.Run)]
    assert read.id == run.id
    assert run.test_set_snapshot_id == source.test_set_snapshot_id
    assert run.judge_model == source.judge_model


async def test_a_replay_on_a_retired_groq_model_is_refused() -> None:
    source = _imported_source()
    body = _replay_body(None)
    body.model = "llama-3.3-70b-versatile"
    with pytest.raises(HTTPException) as exc:
        await replay_run(source.id, body, BackgroundTasks(), _ReplayDb(source))  # type: ignore[arg-type]
    assert exc.value.status_code == 400
    assert "retired on 16 Aug 2026" in exc.value.detail


async def test_a_refused_address_creates_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_ENDPOINTS", False)
    source = _imported_source()
    db = _ReplayDb(source)
    with pytest.raises(HTTPException):
        await replay_run(source.id, _replay_body(_endpoint_in()), BackgroundTasks(), db)  # type: ignore[arg-type]
    assert db.added == []


# --- the API's own answers --------------------------------------------------


def test_a_malformed_body_is_a_422_that_does_not_echo_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "EVALLAB_API_KEY", "")
    client = TestClient(app)
    body = {"test_set_id": "not-a-uuid", "agent_id": str(uuid4()), "endpoint": {"api_key": KEY}}
    response = client.post("/api/v1/runs", json=body)
    assert response.status_code == 422
    assert KEY not in response.text
    # Still says where and why.
    locs = [tuple(e["loc"]) for e in response.json()["detail"]]
    assert ("body", "endpoint", "base_url") in locs


def test_health_says_whether_endpoints_are_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_ENDPOINTS", True)
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_ENDPOINTS", False)
    data = TestClient(app).get("/api/v1/health").json()
    assert (data["custom_endpoints"], data["private_endpoints"]) == (True, False)


# --- cost -------------------------------------------------------------------


def _result(**fields: Any) -> Any:
    base: dict[str, Any] = {
        "id": uuid4(),
        "test_case_id": uuid4(),
        "test_case": None,
        "judge_score": 4,
        "error": None,
        "judge_reasoning": None,
        "agent_input_tokens": 100,
        "agent_output_tokens": 20,
        "judge_input_tokens": 300,
        "judge_output_tokens": 30,
        "dim_accuracy": None,
        "dim_completeness": None,
        "dim_tone": None,
        "dim_safety": None,
    }
    base.update(fields)
    return SimpleNamespace(**base)


def test_an_endpoint_runs_agent_calls_are_unpriced_even_with_a_groq_model_name() -> None:
    groq = compute_stats(
        [_result()], agent_model="openai/gpt-oss-20b", judge_model="openai/gpt-oss-120b"
    )
    assert groq.has_unpriced_calls is False and groq.estimated_cost_usd > 0

    custom = compute_stats(
        [_result()],
        agent_model="openai/gpt-oss-20b",
        judge_model="openai/gpt-oss-120b",
        agent_endpoint=LOCAL,
    )
    assert custom.has_unpriced_calls is True
    # What is shown, if anything, is the judge's part alone.
    judge_only = compute_stats(
        [_result(agent_input_tokens=None, agent_output_tokens=None)],
        judge_model="openai/gpt-oss-120b",
    )
    assert custom.estimated_cost_usd == pytest.approx(judge_only.estimated_cost_usd)


def test_a_side_that_was_not_called_here_is_not_unpriced() -> None:
    # An import or a re-judge never called its agent: no agent tokens.
    imported = compute_stats(
        [_result(agent_input_tokens=None, agent_output_tokens=None)],
        agent_model="gpt-4o (imported label)",
        judge_model="openai/gpt-oss-120b",
    )
    assert imported.has_unpriced_calls is False


def test_an_unknown_model_is_unpriced_not_free() -> None:
    stats = compute_stats(
        [_result()], agent_model="some-new-model", judge_model="openai/gpt-oss-120b"
    )
    assert stats.has_unpriced_calls is True
    old_judge = compute_stats(
        [_result(agent_input_tokens=None, agent_output_tokens=None)],
        judge_model="llama-3.1-8b-instant",
    )
    assert old_judge.has_unpriced_calls is True

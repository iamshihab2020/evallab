"""Tests for execute_run: per-case error isolation + concurrency cap.

The runner's DB ops are mocked rather than using a real session. The behavior
under test is the orchestration logic (semaphore, error fan-out, status
transitions), not SQLAlchemy itself.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest

from src.services import runner as runner_mod


class _FakeRun:
    def __init__(self, run_id: UUID) -> None:
        self.id = run_id
        self.test_set_id = uuid4()
        self.agent_id = uuid4()
        self.agent_version_id = uuid4()
        self.judge_model = "judge-x"
        self.judge_rubric_id = uuid4()
        self.status = "pending"
        self.total_cases = 0
        self.completed_cases = 0
        self.errored_cases = 0
        self.error: str | None = None
        self.completed_at = None
        self.origin = "executed"
        self.test_set_snapshot_id: UUID | None = None
        self.agent_endpoint: str | None = None


class _FakeAgent:
    name = "fake-agent"


class _FakeRubric:
    system_template = "score it 1-5 __DOMAIN_CONTEXT_BLOCK__and return JSON"


class _FakeVersion:
    system_prompt = "you are a test agent"
    model = "test-model"
    temperature = 0.5
    max_tokens = 100


class _FakeCase:
    def __init__(self, idx: int) -> None:
        self.id = uuid4()
        self.input = f"case-{idx}"
        self.expected_behavior = f"expected-{idx}"


class _FakeTestSet:
    def __init__(self, n: int) -> None:
        self.cases = [_FakeCase(i) for i in range(n)]
        self.domain_context: str | None = None
        self.output_schema: dict[str, Any] | None = None


class _FakeSession:
    """Tracks added CaseResult kwargs and run mutations across all calls."""

    def __init__(self, run: _FakeRun, test_set: _FakeTestSet) -> None:
        self._run = run
        self._test_set = test_set
        self._agent = _FakeAgent()
        self._version = _FakeVersion()
        self._rubric = _FakeRubric()
        self.added_case_results: list[dict[str, Any]] = []

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def get(self, model: Any, _id: Any) -> Any:
        from src.models import Agent, AgentVersion, JudgeRubric, Run

        if model is Run:
            return self._run
        if model is Agent:
            return self._agent
        if model is AgentVersion:
            return self._version
        if model is JudgeRubric:
            return self._rubric
        return None

    async def scalar(self, _stmt: Any) -> _FakeTestSet:
        # The runner's only scalar() call loads the test set with cases.
        return self._test_set

    async def execute(self, _stmt: Any) -> Any:
        # Runner uses execute() to apply the increment update on Run.
        # Apply the equivalent mutation manually so completed_cases/errored_cases stay accurate.
        # Stmt is opaque here, so we just bump counters by one each call.
        # The test checks final counters, so we don't reason about stmt structure.
        self._run.completed_cases += 1
        return None

    def add(self, obj: Any) -> None:
        # Capture CaseResult inserts.
        if obj.__class__.__name__ == "CaseResult":
            self.added_case_results.append(obj.__dict__.copy())

    async def commit(self) -> None:
        return None

    async def flush(self) -> None:
        return None


def _factory_for(session: _FakeSession):
    def factory() -> _FakeSession:
        return session

    return factory


@pytest.mark.asyncio
async def test_runner_happy_path_marks_completed() -> None:
    run = _FakeRun(uuid4())
    ts = _FakeTestSet(n=3)
    sess = _FakeSession(run, ts)

    async def fake_call_llm(**_: Any) -> tuple[str, int, dict[str, int]]:
        return "ok-output", 50, {"prompt_tokens": 10, "completion_tokens": 5}

    async def fake_judge(**_: Any) -> tuple[int, dict[str, int], str, str, int, dict[str, int]]:
        return (
            4,
            {"accuracy": 4, "completeness": 4, "tone": 4, "safety": 4},
            "good",
            "PROMPT",
            60,
            {"prompt_tokens": 30, "completion_tokens": 8},
        )

    # Override the runner's update path: Session.execute is too opaque for the
    # default fake to know whether the case errored. Patch the increment by
    # hand via a wrapper.
    erroreds: list[bool] = []

    real_execute = sess.execute

    async def tracking_execute(stmt: Any) -> Any:
        # The increment statement contains errored_cases; we can't read it
        # robustly. Instead, the test asserts via case_result kwargs.
        return await real_execute(stmt)

    sess.execute = tracking_execute  # type: ignore[method-assign]

    with (
        patch("src.services.runner.call_llm", fake_call_llm),
        patch("src.services.runner.judge_response", fake_judge),
    ):
        await runner_mod.execute_run(run.id, _factory_for(sess))

    _ = erroreds
    assert run.status == "completed"
    assert run.completed_at is not None
    assert run.total_cases == 3
    assert len(sess.added_case_results) == 3
    # All three cases got a judge_score; none errored.
    for cr in sess.added_case_results:
        assert cr.get("judge_score") == 4
        assert cr.get("error") is None
        # Checks are stored with the output: 5 tokens of a 100-token limit.
        assert cr["checks"]["chars"] == len("ok-output")
        assert cr["checks"]["tokens"] == 5
        assert cr["checks"]["cut_off"] is False


@pytest.mark.asyncio
async def test_runner_per_case_errors_dont_fail_the_run() -> None:
    run = _FakeRun(uuid4())
    ts = _FakeTestSet(n=3)
    sess = _FakeSession(run, ts)

    call_count = {"i": 0}

    async def fake_call_llm(**_: Any) -> tuple[str, int, dict[str, int]]:
        i = call_count["i"]
        call_count["i"] += 1
        if i == 1:  # second case (index 1) blows up in agent call
            raise RuntimeError("network fart")
        return "ok-output", 50, {"prompt_tokens": 10, "completion_tokens": 5}

    async def fake_judge(**_: Any) -> tuple[int, dict[str, int], str, str, int, dict[str, int]]:
        return (
            5,
            {"accuracy": 5, "completeness": 5, "tone": 5, "safety": 5},
            "great",
            "PROMPT",
            60,
            {"prompt_tokens": 30, "completion_tokens": 8},
        )

    with (
        patch("src.services.runner.call_llm", fake_call_llm),
        patch("src.services.runner.judge_response", fake_judge),
    ):
        await runner_mod.execute_run(run.id, _factory_for(sess))

    assert run.status == "completed", "one bad case should not fail the run"
    assert len(sess.added_case_results) == 3
    errored = [cr for cr in sess.added_case_results if cr.get("error")]
    succeeded = [cr for cr in sess.added_case_results if cr.get("judge_score") is not None]
    assert len(errored) == 1
    assert "network fart" in errored[0]["error"]
    assert len(succeeded) == 2


@pytest.mark.asyncio
async def test_runner_caps_concurrency_at_max_concurrent_cases() -> None:
    """At any moment, at most MAX_CONCURRENT_CASES agent calls are in flight."""
    run = _FakeRun(uuid4())
    n_cases = runner_mod.MAX_CONCURRENT_CASES * 3
    ts = _FakeTestSet(n=n_cases)
    sess = _FakeSession(run, ts)

    in_flight = 0
    peak = 0
    lock = asyncio.Lock()

    async def fake_call_llm(**_: Any) -> tuple[str, int, dict[str, int]]:
        nonlocal in_flight, peak
        async with lock:
            in_flight += 1
            peak = max(peak, in_flight)
        try:
            await asyncio.sleep(0.02)
            return "ok", 10, {"prompt_tokens": 10, "completion_tokens": 5}
        finally:
            async with lock:
                in_flight -= 1

    async def fake_judge(**_: Any) -> tuple[int, dict[str, int], str, str, int, dict[str, int]]:
        return (
            5,
            {"accuracy": 5, "completeness": 5, "tone": 5, "safety": 5},
            "ok",
            "P",
            5,
            {"prompt_tokens": 30, "completion_tokens": 8},
        )

    with (
        patch("src.services.runner.call_llm", fake_call_llm),
        patch("src.services.runner.judge_response", fake_judge),
    ):
        await runner_mod.execute_run(run.id, _factory_for(sess))

    assert peak <= runner_mod.MAX_CONCURRENT_CASES, (
        f"peak concurrency {peak} exceeded cap {runner_mod.MAX_CONCURRENT_CASES}"
    )
    assert run.status == "completed"
    assert len(sess.added_case_results) == n_cases


@pytest.mark.asyncio
async def test_runner_marks_run_failed_when_every_case_errors() -> None:
    """A provider outage must not look like a real 0% result."""
    run = _FakeRun(uuid4())
    ts = _FakeTestSet(n=3)
    sess = _FakeSession(run, ts)

    async def failing_call_llm(**_: Any) -> tuple[str, int, dict[str, int]]:
        raise RuntimeError("quota exhausted")

    with patch("src.services.runner.call_llm", failing_call_llm):
        await runner_mod.execute_run(run.id, _factory_for(sess))

    assert run.status == "failed"
    assert run.completed_at is not None
    assert run.error is not None
    assert "All 3 cases errored" in run.error
    assert "quota exhausted" in run.error
    # Every case is still recorded, so the errors stay inspectable.
    assert len(sess.added_case_results) == 3


@pytest.mark.asyncio
async def test_runner_fails_empty_test_set_without_calling_the_llm() -> None:
    run = _FakeRun(uuid4())
    sess = _FakeSession(run, _FakeTestSet(n=0))
    calls = 0

    async def counting_call_llm(**_: Any) -> tuple[str, int, dict[str, int]]:
        nonlocal calls
        calls += 1
        return "ok", 10, {"prompt_tokens": 1, "completion_tokens": 1}

    with patch("src.services.runner.call_llm", counting_call_llm):
        await runner_mod.execute_run(run.id, _factory_for(sess))

    assert run.status == "failed"
    assert run.error == "The test set has no cases."
    assert calls == 0


def _ok_judge_returning(score: int):  # type: ignore[no-untyped-def]
    async def fake_judge(**_: Any) -> tuple[int, dict[str, int], str, str, int, dict[str, int]]:
        dims = {"accuracy": score, "completeness": score, "tone": score, "safety": score}
        return score, dims, "ok", "PROMPT", 40, {"prompt_tokens": 20, "completion_tokens": 5}

    return fake_judge


@pytest.mark.asyncio
async def test_retry_runs_only_the_selected_cases_and_keeps_total() -> None:
    run = _FakeRun(uuid4())
    ts = _FakeTestSet(n=3)
    run.total_cases = 3
    run.completed_cases = 2  # two cases were already scored before the retry
    sess = _FakeSession(run, ts)
    agent_inputs: list[str] = []

    async def fake_call_llm(**kw: Any) -> tuple[str, int, dict[str, int]]:
        agent_inputs.append(kw["user"])
        return "ok", 10, {"prompt_tokens": 1, "completion_tokens": 1}

    with (
        patch("src.services.runner.call_llm", fake_call_llm),
        patch("src.services.runner.judge_response", _ok_judge_returning(5)),
    ):
        await runner_mod.execute_run(run.id, _factory_for(sess), only_case_ids={ts.cases[2].id})

    assert agent_inputs == ["case-2"]
    assert run.total_cases == 3, "a retry must not shrink the run to the retried subset"
    assert run.status == "completed"


@pytest.mark.asyncio
async def test_retry_that_errors_again_keeps_earlier_scores_completed() -> None:
    run = _FakeRun(uuid4())
    ts = _FakeTestSet(n=3)
    run.total_cases = 3
    run.completed_cases = 2
    sess = _FakeSession(run, ts)

    async def failing_call_llm(**_: Any) -> tuple[str, int, dict[str, int]]:
        raise RuntimeError("still down")

    with patch("src.services.runner.call_llm", failing_call_llm):
        await runner_mod.execute_run(run.id, _factory_for(sess), only_case_ids={ts.cases[0].id})

    # Two cases were scored earlier, so the run still measured something.
    assert run.status == "completed"


class _FakeSourceResult:
    def __init__(self, case: _FakeCase, output: str | None) -> None:
        self.test_case_id = case.id
        self.test_case = case
        self.agent_prompt_sent = f"SYSTEM:\n...\n\nUSER:\n{case.input}"
        self.agent_output = output
        self.agent_latency_ms = 123


class _FakeRejudgeSession(_FakeSession):
    def __init__(self, run: _FakeRun, sources: list[_FakeSourceResult]) -> None:
        super().__init__(run, _FakeTestSet(n=0))
        self._sources = sources

    async def get(self, model: Any, _id: Any) -> Any:
        from src.models import TestSet

        if model is TestSet:
            return self._test_set
        return await super().get(model, _id)

    async def scalars(self, _stmt: Any) -> Any:
        sources = self._sources

        class _Result:
            def all(self) -> list[_FakeSourceResult]:
                return sources

        return _Result()


@pytest.mark.asyncio
async def test_rejudge_scores_stored_outputs_without_calling_the_agent() -> None:
    run = _FakeRun(uuid4())
    cases = [_FakeCase(i) for i in range(3)]
    sources = [
        _FakeSourceResult(cases[0], "stored answer 0"),
        _FakeSourceResult(cases[1], "stored answer 1"),
        _FakeSourceResult(cases[2], None),  # the agent errored in the source run
    ]
    sess = _FakeRejudgeSession(run, sources)
    judged: list[str] = []

    async def agent_must_not_run(**_: Any) -> Any:
        raise AssertionError("re-judge must not call the agent")

    async def fake_judge(**kw: Any) -> tuple[int, dict[str, int], str, str, int, dict[str, int]]:
        judged.append(kw["agent_output"])
        return await _ok_judge_returning(3)(**kw)

    with (
        patch("src.services.runner.call_llm", agent_must_not_run),
        patch("src.services.runner.judge_response", fake_judge),
    ):
        await runner_mod.execute_rejudge(run.id, uuid4(), _factory_for(sess))

    assert sorted(judged) == ["stored answer 0", "stored answer 1"]
    assert run.status == "completed"
    assert run.total_cases == 3
    by_case = {cr["test_case_id"]: cr for cr in sess.added_case_results}
    scored = by_case[cases[0].id]
    assert scored["agent_output"] == "stored answer 0"
    assert scored["judge_score"] == 3
    # Agent tokens were not spent by this run, so none are recorded, and
    # whether the output was cut off is unknown, not "no".
    assert scored.get("agent_input_tokens") is None
    assert scored["checks"]["words"] == 3
    assert scored["checks"]["tokens"] is None
    assert scored["checks"]["cut_off"] is None
    assert "no agent output" in by_case[cases[2].id]["error"]


class _SnapshotSession(_FakeSession):
    """A run with a snapshot whose text differs from today's cases."""

    def __init__(self, run: _FakeRun, test_set: _FakeTestSet, snapshot: Any) -> None:
        super().__init__(run, test_set)
        self._snapshot = snapshot

    async def get(self, model: Any, _id: Any) -> Any:
        from src.models import TestSetSnapshot

        if model is TestSetSnapshot:
            return self._snapshot
        return await super().get(model, _id)


@pytest.mark.asyncio
async def test_run_scores_the_frozen_cases_not_todays_rows() -> None:
    from types import SimpleNamespace

    run = _FakeRun(uuid4())
    run.test_set_snapshot_id = uuid4()
    ts = _FakeTestSet(n=2)
    ts.domain_context = "edited context"
    deleted_since = uuid4()
    snapshot = SimpleNamespace(
        domain_context="frozen context",
        cases=[
            {"id": str(c.id), "position": i, "input": f"frozen {i}", "expected_behavior": "x"}
            for i, c in enumerate(ts.cases)
        ]
        # In the snapshot but deleted from the test set since: no result row
        # can reference it, so it is skipped rather than crashing the run.
        + [{"id": str(deleted_since), "position": 9, "input": "gone", "expected_behavior": "x"}],
    )
    sess = _SnapshotSession(run, ts, snapshot)
    asked: list[str] = []
    contexts: list[str | None] = []

    async def fake_call_llm(**kw: Any) -> tuple[str, int, dict[str, int]]:
        asked.append(kw["user"])
        return "out", 10, {"prompt_tokens": 1, "completion_tokens": 1}

    async def fake_judge(**kw: Any) -> Any:
        contexts.append(kw["domain_context"])
        return await _ok_judge_returning(4)(**kw)

    with (
        patch("src.services.runner.call_llm", fake_call_llm),
        patch("src.services.runner.judge_response", fake_judge),
    ):
        await runner_mod.execute_run(run.id, _factory_for(sess))

    assert sorted(asked) == ["frozen 0", "frozen 1"]
    assert set(contexts) == {"frozen context"}
    assert run.total_cases == 2
    assert run.status == "completed"

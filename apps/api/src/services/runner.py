"""Run executor: orchestrates one eval run with concurrency + per-case error isolation.

Three entry points share the same bookkeeping:

- ``execute_run`` calls the agent, then the judge, for each case.
- ``execute_rejudge`` scores the stored agent outputs of a source run with this
  run's judge. It never calls the agent, so it costs judge calls only.
- ``execute_imported`` scores outputs supplied in an import file. It never calls
  a model other than the judge either.

Both accept ``only_case_ids`` so a finished run can retry just the cases that
errored or never ran, instead of being re-run from scratch.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from src.models import (
    Agent,
    AgentVersion,
    CaseResult,
    ImportedOutput,
    JudgeRubric,
    Run,
    TestCase,
    TestSet,
    TestSetSnapshot,
)

from . import endpoints, keyvault
from .checks import compute_checks
from .endpoints import Endpoint, EndpointError
from .judge import judge_response
from .llm import call_llm

logger = logging.getLogger(__name__)

MAX_CONCURRENT_CASES = 5

SessionFactory = async_sessionmaker[AsyncSession]


@dataclass(frozen=True)
class _JudgeSetup:
    judge_model: str
    judge_template: str
    domain_context: str | None


def _error_text(exc: Exception) -> str:
    return f"{type(exc).__name__}: {str(exc)[:500]}"


def _no_redaction(text: str) -> str:
    return text


def _checks(
    output: str,
    *,
    tokens: int | None,
    max_tokens: int | None,
    schema: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """The output's checks, stored with it. A bug here must never fail a case:
    the value is a cache, computed again on read when missing."""
    try:
        return compute_checks(output, tokens=tokens, max_tokens=max_tokens, schema=schema)
    except Exception:
        logger.exception("checks failed on one output")
        return None


@dataclass(frozen=True)
class _FrozenCases:
    """A run's snapshot: case text by id, in position order, and the context."""

    cases: dict[UUID, tuple[str, str]]
    domain_context: str | None


async def _frozen_cases(db: AsyncSession, run: Run) -> _FrozenCases | None:
    """The cases the run pinned, or None for a run without a snapshot.

    Every run has one since migration 0013; the None path only covers a row
    written by older code against a database that was not migrated.
    """
    if run.test_set_snapshot_id is None:
        return None
    snapshot = await db.get(TestSetSnapshot, run.test_set_snapshot_id)
    if snapshot is None:
        return None
    ordered = sorted(snapshot.cases, key=lambda c: c["position"])
    return _FrozenCases(
        cases={UUID(c["id"]): (c["input"], c["expected_behavior"]) for c in ordered},
        domain_context=snapshot.domain_context,
    )


async def _judge_into(
    setup: _JudgeSetup,
    result_kwargs: dict[str, object],
    *,
    case_input: str,
    agent_output: str,
    expected: str,
) -> None:
    """Score one output and add the judge fields to ``result_kwargs``. May raise."""
    (
        score,
        dim_scores,
        reasoning,
        judge_full_prompt,
        judge_latency,
        judge_usage,
    ) = await judge_response(
        model=setup.judge_model,
        judge_template=setup.judge_template,
        input=case_input,
        agent_output=agent_output,
        expected_behavior=expected,
        domain_context=setup.domain_context,
    )
    result_kwargs.update(
        judge_prompt_sent=judge_full_prompt,
        judge_score=score,
        judge_reasoning=reasoning,
        judge_latency_ms=judge_latency,
        judge_input_tokens=judge_usage["prompt_tokens"],
        judge_output_tokens=judge_usage["completion_tokens"],
        dim_accuracy=dim_scores["accuracy"],
        dim_completeness=dim_scores["completeness"],
        dim_tone=dim_scores["tone"],
        dim_safety=dim_scores["safety"],
    )


async def _record(
    db_factory: SessionFactory,
    run_id: UUID,
    result_kwargs: dict[str, object],
    errored: bool,
) -> None:
    async with db_factory() as db:
        db.add(CaseResult(**result_kwargs))
        stmt = (
            update(Run)
            .where(Run.id == run_id)
            .values(
                completed_cases=Run.completed_cases + 1,
                errored_cases=Run.errored_cases + (1 if errored else 0),
            )
        )
        await db.execute(stmt)
        await db.commit()


async def _run_cases(
    db_factory: SessionFactory,
    run_id: UUID,
    case_ids: list[UUID],
    process: Callable[[UUID], Awaitable[tuple[dict[str, object], str | None]]],
) -> list[str]:
    """Process each case under the concurrency cap; return the per-case errors."""
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_CASES)
    case_errors: list[str] = []

    async def one(case_id: UUID) -> None:
        async with semaphore:
            result_kwargs, error = await process(case_id)
            if error is not None:
                result_kwargs["error"] = error
                case_errors.append(error)
                logger.warning("run %s case %s errored: %s", run_id, case_id, error)
            await _record(db_factory, run_id, result_kwargs, error is not None)

    await asyncio.gather(*(one(cid) for cid in case_ids))
    return case_errors


async def _finish(
    db_factory: SessionFactory,
    run_id: UUID,
    *,
    scored_before: int,
    attempted: int,
    case_errors: list[str],
) -> None:
    # A run where nothing was scored measured nothing (typically a provider
    # outage or an exhausted quota). Calling it "completed" would show a 0% pass
    # rate that looks like a real, terrible result.
    all_errored = scored_before == 0 and len(case_errors) == attempted
    async with db_factory() as db:
        run = await db.get(Run, run_id)
        if run is not None:
            if all_errored:
                run.status = "failed"
                run.error = (
                    f"All {run.total_cases} cases errored, so nothing was scored. "
                    f"First error: {case_errors[0]}"
                )
            else:
                run.status = "completed"
            run.completed_at = datetime.now(UTC)
            await db.commit()
    logger.info("run %s %s", run_id, "failed" if all_errored else "completed")


async def _fail(db_factory: SessionFactory, run_id: UUID, message: str) -> None:
    try:
        async with db_factory() as db:
            run = await db.get(Run, run_id)
            if run is not None:
                run.status = "failed"
                run.error = message
                run.completed_at = datetime.now(UTC)
                await db.commit()
    except Exception:
        logger.exception("failed to mark run %s as failed", run_id)


async def _endpoint_for(run: Run) -> Endpoint | str | None:
    """The run's custom endpoint from the vault, checked again now; None for
    Groq; an error message when the key is gone or the address is refused."""
    if run.agent_endpoint is None:
        return None
    endpoint = keyvault.get(run.id)
    if endpoint is None or endpoint.base_url != run.agent_endpoint:
        return (
            f"The key for {run.agent_endpoint} is no longer held: keys are kept in "
            "memory only, and the server restarted. Retry the run and give the key again."
        )
    try:
        # Again at the start, not only when the request came in: an address
        # can resolve differently minutes later.
        await endpoints.validate(endpoint.base_url)
    except EndpointError as e:
        return str(e)
    return endpoint


async def execute_run(
    run_id: UUID,
    db_factory: SessionFactory,
    only_case_ids: set[UUID] | None = None,
) -> None:
    """Execute a run end-to-end, or only ``only_case_ids``. Per-case errors don't fail it.

    A key held for the run is dropped when this returns, however it ends.
    """
    try:
        await _execute_run(run_id, db_factory, only_case_ids)
    finally:
        keyvault.drop(run_id)


async def _execute_run(
    run_id: UUID,
    db_factory: SessionFactory,
    only_case_ids: set[UUID] | None,
) -> None:
    redact = _no_redaction
    try:
        async with db_factory() as db:
            run = await db.get(Run, run_id)
            if run is None:
                logger.error("execute_run: run %s not found", run_id)
                return

            test_set = await db.scalar(
                select(TestSet)
                .where(TestSet.id == run.test_set_id)
                .options(selectinload(TestSet.cases)),
            )
            agent = await db.get(Agent, run.agent_id)
            # Read prompt-shaping fields from the pinned version, not the live
            # agent. This is the whole point of versioning: a run's prompt is
            # immutable even if the agent is later edited.
            version = (
                await db.get(AgentVersion, run.agent_version_id)
                if run.agent_version_id is not None
                else None
            )
            # The pinned rubric, for the same reason as the pinned version: the
            # run must be scored by the rubric it recorded, not today's latest.
            rubric = await db.get(JudgeRubric, run.judge_rubric_id)
            if test_set is None or agent is None or version is None or rubric is None:
                run.status = "failed"
                run.error = "Test set, agent, pinned agent version, or judge rubric not found"
                run.completed_at = datetime.now(UTC)
                await db.commit()
                return
            endpoint = await _endpoint_for(run)
            if isinstance(endpoint, str):
                run.status = "failed"
                run.error = endpoint
                run.completed_at = datetime.now(UTC)
                await db.commit()
                return
            if endpoint is not None:
                # A server may echo the key in an error body, and errors are
                # stored and logged.
                redact = endpoint.redact

            # Score the frozen copy, not today's rows: a case edited after the
            # run started must not change what the run (or its retry) measures.
            frozen = await _frozen_cases(db, run)
            live_ids = {c.id for c in test_set.cases}
            if frozen is not None:
                # A case deleted since the snapshot cannot hold a result row
                # (case_results references test_cases), so it is skipped.
                texts = {cid: t for cid, t in frozen.cases.items() if cid in live_ids}
                domain_context = frozen.domain_context
            else:
                texts = {c.id: (c.input, c.expected_behavior) for c in test_set.cases}
                domain_context = test_set.domain_context
            if only_case_ids is not None:
                texts = {cid: t for cid, t in texts.items() if cid in only_case_ids}
            if not texts:
                # POST /runs refuses empty test sets; this guards a set emptied
                # between the request and the background task starting.
                run.status = "failed"
                run.error = "The test set has no cases."
                run.completed_at = datetime.now(UTC)
                await db.commit()
                return
            scored_before = run.completed_cases - run.errored_cases
            run.status = "running"
            if only_case_ids is None:
                run.total_cases = len(texts)
            await db.commit()

            setup = _JudgeSetup(
                judge_model=run.judge_model,
                judge_template=rubric.system_template,
                domain_context=domain_context,
            )
            agent_system = version.system_prompt
            agent_model = version.model
            agent_temp = version.temperature
            agent_max_tokens = version.max_tokens
            output_schema = test_set.output_schema
            payloads = texts

        async def process(case_id: UUID) -> tuple[dict[str, object], str | None]:
            case_input, expected = payloads[case_id]
            result_kwargs: dict[str, object] = {"run_id": run_id, "test_case_id": case_id}
            # Agent first, then judge, recorded separately so the agent's token
            # spend is kept even when the judge later errors. Costs reflect what
            # the run actually spent, not what it usefully measured.
            try:
                agent_output, agent_latency, agent_usage = await call_llm(
                    model=agent_model,
                    system=agent_system,
                    user=case_input,
                    temperature=agent_temp,
                    max_tokens=agent_max_tokens,
                    endpoint=endpoint,
                )
            except Exception as ae:
                return result_kwargs, redact(_error_text(ae))
            result_kwargs.update(
                agent_prompt_sent=f"SYSTEM:\n{agent_system}\n\nUSER:\n{case_input}",
                agent_output=agent_output,
                agent_latency_ms=agent_latency,
                agent_input_tokens=agent_usage["prompt_tokens"],
                agent_output_tokens=agent_usage["completion_tokens"],
                checks=_checks(
                    agent_output,
                    tokens=agent_usage["completion_tokens"],
                    max_tokens=agent_max_tokens,
                    schema=output_schema,
                ),
            )
            try:
                await _judge_into(
                    setup,
                    result_kwargs,
                    case_input=case_input,
                    agent_output=agent_output,
                    expected=expected,
                )
            except Exception as je:
                return result_kwargs, _error_text(je)
            return result_kwargs, None

        case_errors = await _run_cases(db_factory, run_id, list(payloads), process)
        await _finish(
            db_factory,
            run_id,
            scored_before=scored_before,
            attempted=len(payloads),
            case_errors=case_errors,
        )

    except Exception as e:
        # An agent call's errors are caught per case, so an exception here
        # comes from setup or the database and carries no endpoint reply.
        logger.exception("execute_run %s outer failure", run_id)
        await _fail(db_factory, run_id, redact(_error_text(e)))


@dataclass(frozen=True)
class _StoredOutput:
    case_input: str
    expected: str
    agent_prompt_sent: str | None
    agent_output: str | None
    agent_latency_ms: int | None


# Loads the outputs a run should score, keyed by test case. Returns an error
# message instead when there is nothing to score.
_OutputLoader = Callable[[AsyncSession, Run], Awaitable[dict[UUID, _StoredOutput] | str]]


async def _judge_stored(
    run_id: UUID,
    db_factory: SessionFactory,
    load: _OutputLoader,
    only_case_ids: set[UUID] | None,
    label: str,
) -> None:
    """Score outputs that already exist with this run's judge. Never calls an agent.

    Shared by re-judges (outputs from another run) and imports (outputs from a
    file). Only where the outputs come from differs.
    """
    try:
        async with db_factory() as db:
            run = await db.get(Run, run_id)
            if run is None:
                logger.error("%s: run %s not found", label, run_id)
                return
            rubric = await db.get(JudgeRubric, run.judge_rubric_id)
            test_set = await db.get(TestSet, run.test_set_id)
            loaded: dict[UUID, _StoredOutput] | str = (
                await load(db, run)
                if rubric is not None and test_set is not None
                else "Judge rubric or test set not found."
            )
            if isinstance(loaded, str) or rubric is None or test_set is None:
                run.status = "failed"
                run.error = loaded if isinstance(loaded, str) else "Nothing to score."
                run.completed_at = datetime.now(UTC)
                await db.commit()
                return

            frozen = await _frozen_cases(db, run)
            outputs = {
                case_id: out
                for case_id, out in loaded.items()
                if only_case_ids is None or case_id in only_case_ids
            }
            if frozen is not None:
                # The judge reads the case text the run pinned, not today's.
                outputs = {
                    case_id: replace(
                        out,
                        case_input=frozen.cases[case_id][0],
                        expected=frozen.cases[case_id][1],
                    )
                    if case_id in frozen.cases
                    else out
                    for case_id, out in outputs.items()
                }
            scored_before = run.completed_cases - run.errored_cases
            run.status = "running"
            if only_case_ids is None:
                run.total_cases = len(outputs)
            await db.commit()

            setup = _JudgeSetup(
                judge_model=run.judge_model,
                judge_template=rubric.system_template,
                domain_context=(
                    frozen.domain_context if frozen is not None else test_set.domain_context
                ),
            )
            output_schema = test_set.output_schema

        async def process(case_id: UUID) -> tuple[dict[str, object], str | None]:
            out = outputs[case_id]
            # Agent token counts are left empty: this run never called an agent,
            # so it spent nothing there.
            result_kwargs: dict[str, object] = {
                "run_id": run_id,
                "test_case_id": case_id,
                "agent_prompt_sent": out.agent_prompt_sent,
                "agent_output": out.agent_output,
                "agent_latency_ms": out.agent_latency_ms,
            }
            if out.agent_output is None:
                return result_kwargs, "There is no agent output to score for this case."
            # No token count here (no agent was called), so cut-off is unknown.
            result_kwargs["checks"] = _checks(
                out.agent_output, tokens=None, max_tokens=None, schema=output_schema
            )
            try:
                await _judge_into(
                    setup,
                    result_kwargs,
                    case_input=out.case_input,
                    agent_output=out.agent_output,
                    expected=out.expected,
                )
            except Exception as je:
                return result_kwargs, _error_text(je)
            return result_kwargs, None

        case_errors = await _run_cases(db_factory, run_id, list(outputs), process)
        await _finish(
            db_factory,
            run_id,
            scored_before=scored_before,
            attempted=len(outputs),
            case_errors=case_errors,
        )

    except Exception as e:
        logger.exception("%s %s outer failure", label, run_id)
        await _fail(db_factory, run_id, _error_text(e))


async def execute_rejudge(
    run_id: UUID,
    source_run_id: UUID,
    db_factory: SessionFactory,
    only_case_ids: set[UUID] | None = None,
) -> None:
    """Score the source run's stored outputs with this run's judge and rubric."""

    async def load(db: AsyncSession, _run: Run) -> dict[UUID, _StoredOutput] | str:
        source_results = (
            await db.scalars(
                select(CaseResult)
                .options(selectinload(CaseResult.test_case))
                .where(CaseResult.run_id == source_run_id),
            )
        ).all()
        if not source_results:
            return "The source run's results were not found."
        return {
            cr.test_case_id: _StoredOutput(
                case_input=cr.test_case.input if cr.test_case else "",
                expected=cr.test_case.expected_behavior if cr.test_case else "",
                agent_prompt_sent=cr.agent_prompt_sent,
                agent_output=cr.agent_output,
                agent_latency_ms=cr.agent_latency_ms,
            )
            for cr in source_results
        }

    await _judge_stored(run_id, db_factory, load, only_case_ids, "execute_rejudge")


async def execute_imported(
    run_id: UUID,
    db_factory: SessionFactory,
    only_case_ids: set[UUID] | None = None,
) -> None:
    """Score the outputs supplied in an import file. No model is ever called."""

    async def load(db: AsyncSession, run: Run) -> dict[UUID, _StoredOutput] | str:
        rows = (
            await db.execute(
                select(ImportedOutput.test_case_id, ImportedOutput.output, TestCase)
                .join(TestCase, TestCase.id == ImportedOutput.test_case_id)
                .where(ImportedOutput.run_id == run.id),
            )
        ).all()
        if not rows:
            return "No imported outputs were found for this run."
        return {
            case_id: _StoredOutput(
                case_input=case.input,
                expected=case.expected_behavior,
                agent_prompt_sent=None,
                agent_output=output,
                agent_latency_ms=None,
            )
            for case_id, output, case in rows
        }

    await _judge_stored(run_id, db_factory, load, only_case_ids, "execute_imported")

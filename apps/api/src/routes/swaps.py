"""Swaps: a stored decision on whether a candidate model can replace a baseline.

A swap pairs two completed runs on the same frozen cases, judged by the same
judge model and rubric, and records whether the candidate is no worse than the
baseline by more than a tolerance (services/swap_verdict.py). The result is
computed once, here, stored with its ``report_hash``, and never recomputed on
read. ``/verify`` rebuilds it on request to prove nothing under it changed
(services/swap_report.py). ``/plan`` says, before a swap, how many paired cases
a tolerance needs (services/planner.py).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db import get_db
from src.deps import verify_api_key
from src.models import (
    Agent,
    AgentVersion,
    JudgeRubric,
    Run,
    Swap,
    TestSet,
    TestSetSnapshot,
)
from src.schemas import (
    SwapCreate,
    SwapFlipCase,
    SwapPlan,
    SwapRead,
    SwapResult,
    SwapRunSummary,
    SwapVerification,
)
from src.services import planner, swap_report

router = APIRouter(prefix="/swaps", tags=["swaps"], dependencies=[Depends(verify_api_key)])


async def _summaries(db: AsyncSession, run_ids: Iterable[UUID]) -> dict[UUID, SwapRunSummary]:
    ids = list(set(run_ids))
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(Run, Agent.name, AgentVersion.version, TestSet.name)
            .join(Agent, Agent.id == Run.agent_id)
            .join(TestSet, TestSet.id == Run.test_set_id)
            .join(AgentVersion, AgentVersion.id == Run.agent_version_id, isouter=True)
            .where(Run.id.in_(ids))
        )
    ).all()
    return {
        run.id: SwapRunSummary(
            id=run.id,
            agent_name=agent_name,
            agent_version=version,
            origin=run.origin,
            judge_model=run.judge_model,
            test_set_id=run.test_set_id,
            test_set_name=test_set_name,
            config_hash=run.config_hash,
        )
        for run, agent_name, version, test_set_name in rows
    }


def _read(
    swap: Swap,
    summaries: dict[UUID, SwapRunSummary],
    flip_cases: list[SwapFlipCase] | None = None,
) -> SwapRead:
    return SwapRead(
        id=swap.id,
        name=swap.name,
        baseline_run_id=swap.baseline_run_id,
        candidate_run_id=swap.candidate_run_id,
        tolerance_pp=swap.tolerance_pp,
        alpha=swap.alpha,
        result=SwapResult.model_validate(swap.result),
        report_hash=swap.report_hash,
        created_at=swap.created_at,
        baseline=summaries.get(swap.baseline_run_id),
        candidate=summaries.get(swap.candidate_run_id),
        flip_cases=flip_cases or [],
    )


async def _read_one(db: AsyncSession, swap: Swap) -> SwapRead:
    """A single swap, with its flipped cases' frozen inputs for the report."""
    snapshot = await db.get(TestSetSnapshot, UUID(swap.result["pinned"]["snapshot_id"]))
    return _read(
        swap,
        await _summaries(db, [swap.baseline_run_id, swap.candidate_run_id]),
        swap_report.flip_cases(swap.result, snapshot),
    )


async def _get_swap(db: AsyncSession, swap_id: UUID) -> Swap:
    swap = await db.get(Swap, swap_id)
    if swap is None:
        raise HTTPException(404, "Swap not found")
    return swap


@router.post("", response_model=SwapRead, status_code=status.HTTP_201_CREATED)
async def create_swap(body: SwapCreate, db: AsyncSession = Depends(get_db)) -> SwapRead:
    if body.baseline_run_id == body.candidate_run_id:
        raise HTTPException(400, "Pick two different runs: one baseline, one candidate.")
    baseline = await db.get(Run, body.baseline_run_id)
    candidate = await db.get(Run, body.candidate_run_id)
    if baseline is None or candidate is None:
        raise HTTPException(404, "Run not found")
    if baseline.status != "completed" or candidate.status != "completed":
        raise HTTPException(409, "Both runs must be completed before a swap is decided.")
    if baseline.test_set_snapshot_id != candidate.test_set_snapshot_id:
        raise HTTPException(
            400,
            "The two runs scored different cases (different frozen snapshots), so they "
            "cannot be compared case by case. Run both on the same cases.",
        )
    if baseline.judge_model != candidate.judge_model:
        raise HTTPException(
            400,
            f"The runs were judged by different models ({baseline.judge_model} and "
            f"{candidate.judge_model}). Re-judge one with the other's judge first.",
        )
    if baseline.judge_rubric_id != candidate.judge_rubric_id:
        rubrics = {
            r.id: r.version
            for r in (
                await db.scalars(
                    select(JudgeRubric).where(
                        JudgeRubric.id.in_([baseline.judge_rubric_id, candidate.judge_rubric_id])
                    )
                )
            ).all()
        }
        raise HTTPException(
            400,
            f"The runs were judged with different rubric versions "
            f"(v{rubrics.get(baseline.judge_rubric_id)} and "
            f"v{rubrics.get(candidate.judge_rubric_id)}), so their scores are not on "
            "the same scale.",
        )

    result = await swap_report.build_result(
        db, baseline, candidate, tolerance_pp=body.tolerance_pp, alpha=body.alpha
    )
    swap = Swap(
        name=body.name.strip(),
        baseline_run_id=baseline.id,
        candidate_run_id=candidate.id,
        tolerance_pp=body.tolerance_pp,
        alpha=body.alpha,
        result=result,
        report_hash=swap_report.report_hash(result),
    )
    db.add(swap)
    await db.commit()
    await db.refresh(swap)
    return await _read_one(db, swap)


@router.get("", response_model=list[SwapRead])
async def list_swaps(db: AsyncSession = Depends(get_db)) -> list[SwapRead]:
    swaps = (await db.scalars(select(Swap).order_by(Swap.created_at.desc()))).all()
    summaries = await _summaries(
        db, [rid for s in swaps for rid in (s.baseline_run_id, s.candidate_run_id)]
    )
    return [_read(s, summaries) for s in swaps]


# Declared before /{swap_id}, which would otherwise read "plan" as an id.
@router.get("/plan", response_model=SwapPlan)
async def plan_swap(
    tolerance_pp: float = Query(5.0, gt=0, le=100),
    alpha: float = Query(0.05, gt=0, lt=0.5),
    agreement: float = Query(planner.DEFAULT_AGREEMENT, ge=0, le=1),
    cases: int | None = Query(None, ge=0),
    baseline_run_id: UUID | None = None,
    candidate_run_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
) -> SwapPlan:
    """How many paired cases a tolerance needs, before a swap is made.

    With both run ids, the agreement and the case count are measured from the
    two runs' paired results, as the swap would pair them, and replace the
    ``agreement`` and ``cases`` given.
    """
    if (baseline_run_id is None) != (candidate_run_id is None):
        raise HTTPException(400, "Give both run ids, or neither.")
    if baseline_run_id is not None and candidate_run_id is not None:
        baseline = await db.get(Run, baseline_run_id)
        candidate = await db.get(Run, candidate_run_id)
        if baseline is None or candidate is None:
            raise HTTPException(404, "Run not found")
        # Runs on different snapshots cannot form a swap, so nothing is measured.
        if baseline.test_set_snapshot_id == candidate.test_set_snapshot_id:
            rows = await swap_report.load_rows(db, baseline, candidate, {})
            measured = planner.plan_from_pairs(
                swap_report.paired(rows), tolerance_pp=tolerance_pp, alpha=alpha
            )
            if measured is not None:
                return swap_report.plan_schema(measured, "measured")
    assumed = planner.plan(tolerance_pp=tolerance_pp, alpha=alpha, agreement=agreement, cases=cases)
    return swap_report.plan_schema(assumed, "assumed")


@router.get("/{swap_id}", response_model=SwapRead)
async def get_swap(swap_id: UUID, db: AsyncSession = Depends(get_db)) -> SwapRead:
    return await _read_one(db, await _get_swap(db, swap_id))


@router.get("/{swap_id}/export")
async def export_swap(
    swap_id: UUID,
    export_format: Literal["json"] = Query("json", alias="format"),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """The stored result as its canonical bytes: sha256 of the file is the report hash.

    The hash is not inside the file (a file cannot hold its own digest); it is
    on the page, in /verify and in the X-Report-Hash header.
    """
    swap = await _get_swap(db, swap_id)
    headers = {"Content-Disposition": f'attachment; filename="evallab-swap-{swap_id}.json"'}
    if swap.report_hash is not None:
        headers["X-Report-Hash"] = swap.report_hash
    return Response(
        content=swap_report.canonical_bytes(swap.result),
        media_type="application/json",
        headers=headers,
    )


@router.get("/{swap_id}/verify", response_model=SwapVerification)
async def verify_swap(swap_id: UUID, db: AsyncSession = Depends(get_db)) -> SwapVerification:
    """Rebuild the result from stored data now and compare it with the stored one."""
    swap = await _get_swap(db, swap_id)
    baseline = await db.get(Run, swap.baseline_run_id)
    candidate = await db.get(Run, swap.candidate_run_id)
    if baseline is None or candidate is None:  # the foreign keys refuse this
        raise HTTPException(404, "Run not found")
    return await swap_report.verify(
        db,
        stored=swap.result,
        stored_hash=swap.report_hash,
        baseline=baseline,
        candidate=candidate,
        tolerance_pp=swap.tolerance_pp,
        alpha=swap.alpha,
    )


@router.delete("/{swap_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_swap(swap_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    swap = await _get_swap(db, swap_id)
    await db.delete(swap)
    await db.commit()


async def swap_pinning(db: AsyncSession, run_id: UUID) -> str | None:
    """The name of a swap that pins this run, if any."""
    name: str | None = await db.scalar(
        select(Swap.name)
        .where((Swap.baseline_run_id == run_id) | (Swap.candidate_run_id == run_id))
        .limit(1)
    )
    return name

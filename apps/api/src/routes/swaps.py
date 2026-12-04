"""Swaps: a stored decision on whether a candidate model can replace a baseline.

A swap pairs two completed runs on the same frozen cases, judged by the same
judge model and rubric, and records whether the candidate is no worse than the
baseline by more than a tolerance (services/swap_verdict.py). The result is
computed once, here, and stored.
"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db import get_db
from src.deps import verify_api_key
from src.models import (
    Agent,
    AgentVersion,
    CaseResult,
    JudgeRubric,
    Run,
    Swap,
    TestSet,
    TestSetSnapshot,
)
from src.schemas import (
    SwapCreate,
    SwapFlips,
    SwapMethod,
    SwapRead,
    SwapResult,
    SwapRunSummary,
    SwapSignTest,
)
from src.services.stats import PASS_SCORE
from src.services.swap_verdict import MIN_PAIRED_CASES, decide

router = APIRouter(prefix="/swaps", tags=["swaps"], dependencies=[Depends(verify_api_key)])

# Above this share of shared cases left out, the verdict carries a warning:
# excluding errors can hide a model that crashes where the other answered.
EXCLUDED_WARNING_SHARE = 0.10


def _pairs_in_case_order(
    baseline: Iterable[CaseResult],
    candidate: Iterable[CaseResult],
    order: dict[UUID, int],
) -> tuple[list[tuple[bool, bool]], int, int]:
    """(pairs, excluded_errored, unpaired). Pairs follow the snapshot's case order,
    so the seeded resampling sees the same sequence every time."""
    base = {cr.test_case_id: cr for cr in baseline}
    cand = {cr.test_case_id: cr for cr in candidate}
    shared = set(base) & set(cand)
    unpaired = len(set(base) ^ set(cand))
    pairs: list[tuple[bool, bool]] = []
    excluded = 0
    for case_id in sorted(shared, key=lambda c: (order.get(c, len(order)), str(c))):
        b, c = base[case_id], cand[case_id]
        if b.error or c.error or b.judge_score is None or c.judge_score is None:
            excluded += 1
            continue
        pairs.append((b.judge_score >= PASS_SCORE, c.judge_score >= PASS_SCORE))
    return pairs, excluded, unpaired


def _warnings(paired: int, excluded: int, unpaired: int, guard: bool) -> list[str]:
    out: list[str] = []
    shared = paired + excluded
    if shared and excluded / shared > EXCLUDED_WARNING_SHARE:
        out.append(
            f"{excluded} of {shared} shared cases errored or were not scored on one side "
            "and were left out. If the candidate errored where the baseline answered, "
            "the verdict is too kind to it."
        )
    if unpaired:
        out.append(f"{unpaired} case(s) have a result in only one run and were left out.")
    if guard:
        out.append(
            "No case went from pass to fail. The lower bound uses the exact limit for "
            "zero failures, because resampling cannot show a drop it never saw."
        )
    if 0 < paired < MIN_PAIRED_CASES:
        out.append(f"Only {paired} paired cases; at least {MIN_PAIRED_CASES} are needed.")
    return out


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


def _read(swap: Swap, summaries: dict[UUID, SwapRunSummary]) -> SwapRead:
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
    )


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

    results = (
        await db.scalars(
            select(CaseResult).where(
                CaseResult.run_id.in_([baseline.id, candidate.id]),
            )
        )
    ).all()
    snapshot = await db.get(TestSetSnapshot, baseline.test_set_snapshot_id)
    order = {UUID(c["id"]): c["position"] for c in snapshot.cases} if snapshot is not None else {}
    pairs, excluded, unpaired = _pairs_in_case_order(
        (r for r in results if r.run_id == baseline.id),
        (r for r in results if r.run_id == candidate.id),
        order,
    )
    v = decide(pairs, tolerance_pp=body.tolerance_pp, alpha=body.alpha)
    result = SwapResult(
        verdict=v.verdict,
        reason=v.reason,
        paired_cases=v.paired_cases,
        excluded_errored=excluded,
        unpaired=unpaired,
        baseline_pass_rate=v.baseline_pass_rate,
        candidate_pass_rate=v.candidate_pass_rate,
        difference_pp=v.difference_pp,
        ci_low_pp=v.ci_low_pp,
        ci_high_pp=v.ci_high_pp,
        ci_level=v.ci_level,
        method=SwapMethod(
            resamples=v.resamples,
            seed=v.seed,
            zero_count_guard=v.zero_count_guard,
            version=v.method_version,
        ),
        flips=SwapFlips(to_pass=v.flips_to_pass, to_fail=v.flips_to_fail),
        sign_test=SwapSignTest(
            p_value=v.sign_test_p_value,
            reading=v.sign_test_reading,
        ),
        warnings=_warnings(v.paired_cases, excluded, unpaired, v.zero_count_guard),
    )

    swap = Swap(
        name=body.name.strip(),
        baseline_run_id=baseline.id,
        candidate_run_id=candidate.id,
        tolerance_pp=body.tolerance_pp,
        alpha=body.alpha,
        result=result.model_dump(mode="json"),
    )
    db.add(swap)
    await db.commit()
    await db.refresh(swap)
    return _read(swap, await _summaries(db, [baseline.id, candidate.id]))


@router.get("", response_model=list[SwapRead])
async def list_swaps(db: AsyncSession = Depends(get_db)) -> list[SwapRead]:
    swaps = (await db.scalars(select(Swap).order_by(Swap.created_at.desc()))).all()
    summaries = await _summaries(
        db, [rid for s in swaps for rid in (s.baseline_run_id, s.candidate_run_id)]
    )
    return [_read(s, summaries) for s in swaps]


@router.get("/{swap_id}", response_model=SwapRead)
async def get_swap(swap_id: UUID, db: AsyncSession = Depends(get_db)) -> SwapRead:
    swap = await db.get(Swap, swap_id)
    if swap is None:
        raise HTTPException(404, "Swap not found")
    return _read(swap, await _summaries(db, [swap.baseline_run_id, swap.candidate_run_id]))


@router.delete("/{swap_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_swap(swap_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    swap = await db.get(Swap, swap_id)
    if swap is None:
        raise HTTPException(404, "Swap not found")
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

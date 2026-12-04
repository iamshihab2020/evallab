"""Judge studies: pin a set of baseline runs and compare every rater of their outputs.

The raters of a study are found, not configured: the baseline runs' judge, each
re-judge of those runs (runs.source_run_id), and the human scores saved on their
outputs in the calibration view.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.db import get_db
from src.deps import verify_api_key
from src.models import Agent, AgentVersion, CaseResult, HumanScore, Run, Study, StudyRun, TestSet
from src.schemas import (
    StudyCreate,
    StudyDetail,
    StudyListItem,
    StudyRejudge,
    StudyResults,
    StudyRunInfo,
)
from src.services.study import HUMAN, CallUsage, Rater, ScoredOutput, analyse_study

router = APIRouter(prefix="/studies", tags=["studies"], dependencies=[Depends(verify_api_key)])


def score_changed(created_at: datetime, updated_at: datetime) -> bool:
    """Whether a human score (or its note) was changed after it was first saved.

    The first save is one INSERT, so created_at == updated_at to the microsecond.
    Saving the same score and note again is an UPDATE that changes nothing, which
    SQLAlchemy skips, so updated_at stays put. Any gap is therefore a real change,
    however quick: blind mode shows the judge's score the moment a score is
    picked, so even a change within a second came after seeing it. A negative gap
    means two saves overlapped and the earlier request committed last.
    """
    return updated_at != created_at


@router.get("", response_model=list[StudyListItem])
async def list_studies(db: AsyncSession = Depends(get_db)) -> list[StudyListItem]:
    studies = (await db.scalars(select(Study).order_by(Study.created_at.desc()))).all()
    return [_list_item(s) for s in studies]


@router.post("", response_model=StudyListItem, status_code=status.HTTP_201_CREATED)
async def create_study(body: StudyCreate, db: AsyncSession = Depends(get_db)) -> StudyListItem:
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Give the study a name.")
    if len(set(body.run_ids)) != len(body.run_ids):
        raise HTTPException(400, "Each run can appear in a study only once.")
    if await db.scalar(select(Study.id).where(Study.name == name)) is not None:
        raise HTTPException(409, f"A study named “{name}” already exists.")

    runs = (await db.scalars(select(Run).where(Run.id.in_(body.run_ids)))).all()
    missing = [str(i)[:8] for i in body.run_ids if i not in {r.id for r in runs}]
    if missing:
        raise HTTPException(404, f"Run not found: {', '.join(missing)}")
    problem = baseline_problem(runs)
    if problem:
        raise HTTPException(400, problem)

    study = Study(
        name=name,
        question=body.question,
        runs=[StudyRun(run_id=run_id, position=i) for i, run_id in enumerate(body.run_ids)],
    )
    db.add(study)
    try:
        await db.commit()
    except IntegrityError as e:  # a study of the same name was created meanwhile
        await db.rollback()
        raise HTTPException(409, f"A study named “{name}” already exists.") from e
    await db.refresh(study, attribute_names=["created_at"])
    return StudyListItem(
        id=study.id,
        name=study.name,
        question=study.question,
        created_at=study.created_at,
        run_count=len(body.run_ids),
    )


@router.get("/{study_id}", response_model=StudyDetail)
async def get_study(study_id: UUID, db: AsyncSession = Depends(get_db)) -> StudyDetail:
    study = await db.get(Study, study_id)
    if study is None:
        raise HTTPException(404, "Study not found")
    base_ids = [sr.run_id for sr in study.runs]

    base_rows = (
        await db.execute(
            select(Run, TestSet.name, Agent.name, AgentVersion.version)
            .join(TestSet, TestSet.id == Run.test_set_id)
            .join(Agent, Agent.id == Run.agent_id)
            .outerjoin(AgentVersion, AgentVersion.id == Run.agent_version_id)
            .where(Run.id.in_(base_ids))
        )
    ).all()
    by_id = {row[0].id: row for row in base_rows}
    baselines = [by_id[i] for i in base_ids if i in by_id]
    base_runs = {row[0].id: row[0] for row in baselines}
    baseline_model = baselines[0][0].judge_model if baselines else None

    rejudge_runs = (await db.scalars(select(Run).where(Run.source_run_id.in_(base_ids)))).all()
    rejudges = pick_rejudges(rejudge_runs, base_runs)
    raters = study_raters(baseline_model, [run.judge_model for run in rejudges.values()])
    rater_of_run: dict[UUID, str] = dict.fromkeys(base_runs, baseline_model or "")
    for run in rejudges.values():
        rater_of_run[run.id] = rejudge_key(run.judge_model, baseline_model)

    result_rows = (
        await db.execute(
            select(
                CaseResult.run_id,
                CaseResult.test_case_id,
                CaseResult.agent_output.is_not(None).label("has_output"),
                CaseResult.judge_score,
                CaseResult.judge_latency_ms,
                CaseResult.judge_input_tokens,
                CaseResult.judge_output_tokens,
                HumanScore.score.label("human_score"),
                HumanScore.created_at.label("human_created_at"),
                HumanScore.updated_at.label("human_updated_at"),
            )
            .outerjoin(HumanScore, HumanScore.case_result_id == CaseResult.id)
            .where(CaseResult.run_id.in_(list(rater_of_run)))
            # The bootstrap is seeded, so a fixed row order keeps its interval
            # identical from one page load to the next.
            .order_by(CaseResult.run_id, CaseResult.test_case_id)
        )
    ).all()
    results: dict[UUID, dict[UUID, Any]] = {}
    usage: dict[str, list[CallUsage]] = {}
    for row in result_rows:
        results.setdefault(row.run_id, {})[row.test_case_id] = row
        if row.judge_score is not None:
            usage.setdefault(rater_of_run[row.run_id], []).append(
                CallUsage(row.judge_latency_ms, row.judge_input_tokens, row.judge_output_tokens)
            )

    outputs: list[ScoredOutput] = []
    run_infos: list[StudyRunInfo] = []
    edited = 0
    for run, test_set_name, agent_name, agent_version in baselines:
        own_rejudges = [r for (source, _), r in rejudges.items() if source == run.id]
        produced = 0
        labelled = 0
        for case_id, row in results.get(run.id, {}).items():
            if not row.has_output:  # the agent call failed: nothing to rate
                continue
            produced += 1
            scores: dict[str, int | None] = {rater_of_run[run.id]: row.judge_score}
            # A human score lives on whichever page it was given: the baseline
            # run's calibration view, or a re-judge's (same output either way).
            human_row = row if row.human_score is not None else None
            for rj in own_rejudges:
                rj_row = results.get(rj.id, {}).get(case_id)
                scores[rater_of_run[rj.id]] = rj_row.judge_score if rj_row is not None else None
                if human_row is None and rj_row is not None and rj_row.human_score is not None:
                    human_row = rj_row
            if human_row is not None:
                scores[HUMAN] = human_row.human_score
                labelled += 1
                if score_changed(human_row.human_created_at, human_row.human_updated_at):
                    edited += 1
            outputs.append(ScoredOutput(run.test_set_id, run.agent_id, case_id, scores))

        run_infos.append(
            StudyRunInfo(
                run_id=run.id,
                test_set_id=run.test_set_id,
                test_set_name=test_set_name,
                agent_id=run.agent_id,
                agent_name=agent_name,
                agent_version=agent_version,
                status=run.status,
                total_cases=run.total_cases,
                completed_cases=run.completed_cases,
                errored_cases=run.errored_cases,
                outputs=produced,
                human_scored=labelled,
                rejudges=[
                    StudyRejudge(
                        run_id=rj.id,
                        rater=rater_of_run[rj.id],
                        judge_model=rj.judge_model,
                        status=rj.status,
                        completed_cases=rj.completed_cases,
                        errored_cases=rj.errored_cases,
                        total_cases=rj.total_cases,
                    )
                    for rj in own_rejudges
                ],
            )
        )

    analysis = analyse_study(outputs, raters, usage)
    return StudyDetail(
        id=study.id,
        name=study.name,
        question=study.question,
        created_at=study.created_at,
        baseline_judge_model=baseline_model,
        runs=run_infos,
        results=StudyResults.model_validate(analysis, from_attributes=True),
        human_scores_edited=edited,
    )


@router.delete("/{study_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_study(study_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    study = await db.get(Study, study_id)
    if study is None:
        raise HTTPException(404, "Study not found")
    await db.delete(study)
    await db.commit()


def baseline_problem(runs: Sequence[Run]) -> str | None:
    """Why these runs can't be a study's baselines, or None when they can."""
    for run in runs:
        if run.source_run_id is not None:
            return (
                f"Run {str(run.id)[:8]} is a re-judge. Pick the original runs; "
                "their re-judges are found automatically."
            )
        if run.status != "completed":
            return f"Run {str(run.id)[:8]} is {run.status}. Baselines must have finished."
    judges = sorted({run.judge_model for run in runs})
    if len(judges) > 1:
        return f"The runs use different judges ({', '.join(judges)}). Baselines share one judge."
    if len({run.judge_rubric_id for run in runs}) > 1:
        return "The runs use different judge rubrics. Baselines share one rubric."
    pairs = [(run.test_set_id, run.agent_id) for run in runs]
    if len(set(pairs)) != len(pairs):
        return "Two runs share a test set and agent. Pick one run per (test set, agent)."
    return None


def pick_rejudges(runs: Sequence[Run], baselines: dict[UUID, Run]) -> dict[tuple[UUID, str], Run]:
    """One re-judge per (baseline, judge model): the most complete, and the first of equals.

    Completed beats unfinished, then more scored cases beats fewer, then the
    earlier run wins, so a study's raters stay put: a later re-judge, or one cut
    short by the daily quota, can't quietly replace the one its results came from.
    Re-judges under a different rubric than their baseline are left out: they
    change two things at once, so they are not comparable raters.
    """

    def rank(run: Run) -> tuple[bool, int, float]:
        scored = (run.completed_cases or 0) - (run.errored_cases or 0)
        return run.status == "completed", scored, -run.started_at.timestamp()

    chosen: dict[tuple[UUID, str], Run] = {}
    # Ascending, so the best candidate for each key is assigned last.
    for run in sorted(runs, key=rank):
        source = baselines.get(run.source_run_id) if run.source_run_id else None
        if source is None or run.judge_rubric_id != source.judge_rubric_id:
            continue
        chosen[(source.id, run.judge_model)] = run
    return chosen


def rejudge_key(judge_model: str, baseline_model: str | None) -> str:
    """A re-judge by the baseline's own model is a repeat: it measures consistency."""
    return f"{judge_model} (repeat)" if judge_model == baseline_model else judge_model


def study_raters(baseline_model: str | None, rejudge_models: Sequence[str]) -> list[Rater]:
    """Baseline judge first, then other judges, then the repeat, then the human."""
    raters: list[Rater] = []
    if baseline_model:
        raters.append(Rater(baseline_model, _short(baseline_model), "judge", baseline_model))
    others = sorted({m for m in rejudge_models if m != baseline_model})
    raters += [Rater(m, _short(m), "judge", m) for m in others]
    if baseline_model and baseline_model in rejudge_models:
        raters.append(
            Rater(
                rejudge_key(baseline_model, baseline_model),
                f"{_short(baseline_model)} (repeat)",
                "judge",
                baseline_model,
            )
        )
    raters.append(Rater(HUMAN, "Human", "human"))
    return raters


def _short(model: str) -> str:
    return model.rsplit("/", 1)[-1]


def _list_item(study: Study) -> StudyListItem:
    return StudyListItem(
        id=study.id,
        name=study.name,
        question=study.question,
        created_at=study.created_at,
        run_count=len(study.runs),
    )

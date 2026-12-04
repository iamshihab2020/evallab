"""Import two models' outputs from a file and judge them as two runs.

The file holds, per case, the input, the expected behaviour, the baseline
model's output and the candidate model's output. Neither model is called: the
outputs may come from another provider, a retired model or a fine-tune served
elsewhere. Only the judge runs, so the cost is two judge calls per case.
"""

from __future__ import annotations

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import DEFAULT_MODEL
from src.db import AsyncSessionLocal, get_db
from src.deps import verify_api_key
from src.models import Agent, AgentVersion, ImportedOutput, JudgeRubric, Run, TestCase, TestSet
from src.schemas import ImportResult, ImportRowError
from src.services.importer import MAX_FILE_BYTES, ImportFileError, parse_import
from src.services.manifest import (
    DEFAULT_PROVIDER,
    RunConfig,
    agent_provider,
    compute_config_hash,
)
from src.services.retirements import format_day, retired_on_groq
from src.services.runner import execute_imported
from src.services.snapshots import get_or_create_snapshot

router = APIRouter(prefix="/imports", tags=["imports"], dependencies=[Depends(verify_api_key)])


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


def _external_agent(label: str, model: str | None, provider: str | None) -> Agent:
    # The prompt-shaping columns are NOT NULL; an external agent has no prompt
    # and no sampling settings we know of, so they hold "" and 0.
    return Agent(
        name=label,
        kind="external",
        provider=provider,
        system_prompt="",
        model=model or label,
        temperature=0.0,
        max_tokens=0,
    )


@router.post("", response_model=ImportResult, status_code=status.HTTP_201_CREATED)
async def import_outputs(
    response: Response,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    name: str = Form(...),
    baseline_label: str = Form(...),
    candidate_label: str = Form(...),
    baseline_model: str | None = Form(None),
    candidate_model: str | None = Form(None),
    baseline_provider: str | None = Form(None),
    candidate_provider: str | None = Form(None),
    domain_context: str | None = Form(None),
    judge_model: str = Form(DEFAULT_MODEL),
    db: AsyncSession = Depends(get_db),
) -> ImportResult:
    test_set_name = _clean(name)
    baseline = _clean(baseline_label)
    candidate = _clean(candidate_label)
    if not test_set_name or not baseline or not candidate:
        raise HTTPException(400, "A name and a label for each model are required.")
    if baseline.casefold() == candidate.casefold():
        raise HTTPException(
            400, "The baseline and the candidate need different labels, or the runs look alike."
        )
    judge = _clean(judge_model) or DEFAULT_MODEL
    retired = retired_on_groq(judge)
    if retired is not None:
        raise HTTPException(
            400,
            f"The judge {judge} was retired by Groq on {format_day(retired.retires_on)}. "
            "Pick a current model.",
        )

    # Read one byte past the limit, so an oversized file is caught without
    # holding more than that in memory.
    data = await file.read(MAX_FILE_BYTES + 1)
    try:
        parsed = parse_import(data, file.filename)
    except ImportFileError as e:
        raise HTTPException(400, str(e)) from e
    if parsed.errors:
        # All or nothing, like the CSV case upload: fix the file and try again.
        response.status_code = status.HTTP_200_OK
        return ImportResult(
            created=False,
            errors=[ImportRowError(row=e.row, message=e.message) for e in parsed.errors],
        )

    rubric = await db.scalar(select(JudgeRubric).order_by(JudgeRubric.version.desc()).limit(1))
    if rubric is None:
        raise HTTPException(500, "No judge rubric found; run `alembic upgrade head`.")

    context = _clean(domain_context)
    test_set = TestSet(
        name=test_set_name,
        description=f"Imported from {file.filename or 'a file'}: {baseline} vs {candidate}.",
        domain_context=context,
    )
    db.add(test_set)
    await db.flush()

    cases = [
        TestCase(
            test_set_id=test_set.id,
            input=row.input,
            expected_behavior=row.expected_behavior,
            category=row.category,
            position=position,
        )
        # From 1, as cases typed in and the seeds are numbered.
        for position, row in enumerate(parsed.rows, start=1)
    ]
    db.add_all(cases)
    await db.flush()
    snapshot = await get_or_create_snapshot(db, test_set.id, cases, context)

    runs: list[Run] = []
    sides = (
        (baseline, _clean(baseline_model), _clean(baseline_provider), "baseline_output"),
        (candidate, _clean(candidate_model), _clean(candidate_provider), "candidate_output"),
    )
    for label, model, provider, column in sides:
        agent = _external_agent(label, model, provider)
        db.add(agent)
        await db.flush()
        version = AgentVersion(
            agent_id=agent.id,
            version=1,
            system_prompt="",
            model=agent.model,
            temperature=0.0,
            max_tokens=0,
        )
        db.add(version)
        await db.flush()
        config = RunConfig(
            provider=agent_provider(agent),
            model=agent.model,
            temperature=0.0,
            max_tokens=0,
            agent_version_id=version.id,
            judge_provider=DEFAULT_PROVIDER,
            judge_model=judge,
            judge_rubric_id=rubric.id,
            test_set_id=test_set.id,
            test_set_snapshot_id=snapshot.id,
        )
        run = Run(
            test_set_id=test_set.id,
            agent_id=agent.id,
            agent_version_id=version.id,
            judge_model=judge,
            judge_rubric_id=rubric.id,
            config_hash=compute_config_hash(config),
            status="pending",
            origin="imported",
            total_cases=len(cases),
            test_set_snapshot_id=snapshot.id,
        )
        db.add(run)
        await db.flush()
        db.add_all(
            ImportedOutput(run_id=run.id, test_case_id=case.id, output=getattr(row, column))
            for case, row in zip(cases, parsed.rows, strict=True)
        )
        runs.append(run)

    await db.commit()
    for run in runs:
        background.add_task(execute_imported, run.id, AsyncSessionLocal)

    return ImportResult(
        created=True,
        cases=len(cases),
        test_set_id=test_set.id,
        test_set_snapshot_id=snapshot.id,
        baseline_run_id=runs[0].id,
        candidate_run_id=runs[1].id,
    )

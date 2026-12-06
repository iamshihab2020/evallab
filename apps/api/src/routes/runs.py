"""Runs endpoints: start, replay, list, detail, compare, drift, retry, delete."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import DEFAULT_MODEL
from src.db import AsyncSessionLocal, get_db
from src.deps import verify_api_key
from src.models import (
    Agent,
    AgentVersion,
    CaseResult,
    CompareInsight,
    ImportedOutput,
    JudgeRubric,
    Run,
    Study,
    StudyRun,
    TestCase,
    TestSet,
    TestSetSnapshot,
)
from src.routes.swaps import swap_pinning
from src.schemas import (
    CaseResultRead,
    CompareInsightContent,
    DriftReport,
    DriftRow,
    EndpointIn,
    FailureCluster,
    PassFlipTest,
    RunCompare,
    RunDetail,
    RunListItem,
    RunRead,
    RunRejudge,
    RunReplay,
    RunRetry,
    RunStart,
)
from src.services import drift, endpoints, keyvault
from src.services.calibration import BOOTSTRAP_RESAMPLES, BOOTSTRAP_SEED
from src.services.checks import CHECKS_VERSION, checks_for
from src.services.clustering import cluster_failures
from src.services.diff_analyzer import PromptSnapshot, explain_diff
from src.services.endpoints import Endpoint, EndpointError
from src.services.exporter import export_run_md
from src.services.manifest import (
    DEFAULT_PROVIDER,
    RunConfig,
    agent_provider,
    build_manifest,
    compute_config_hash,
    config_from_manifest,
    diff_config,
)
from src.services.retirements import for_run, format_day, retired_on_groq, shipped, today_utc
from src.services.runner import execute_imported, execute_rejudge, execute_run
from src.services.significance import ALPHA, pass_flip_test
from src.services.snapshots import get_or_create_snapshot
from src.services.stats import PASS_SCORE, compute_stats

router = APIRouter(
    prefix="/runs",
    tags=["runs"],
    dependencies=[Depends(verify_api_key)],
)


@router.post("", response_model=RunRead, status_code=status.HTTP_201_CREATED)
async def start_run(
    body: RunStart,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> RunRead:
    test_set = await db.get(TestSet, body.test_set_id)
    if test_set is None:
        raise HTTPException(404, "Test set not found")
    cases = list(
        (
            await db.scalars(
                select(TestCase)
                .where(TestCase.test_set_id == body.test_set_id)
                .order_by(TestCase.position),
            )
        ).all(),
    )
    if not cases:
        raise HTTPException(400, "This test set has no cases. Add at least one before running it.")
    agent = await db.get(Agent, body.agent_id)
    if agent is None:
        raise HTTPException(404, "Agent not found")
    if agent.kind == "external":
        raise HTTPException(
            400,
            f"{agent.name} is a label for imported outputs; EvalLab cannot call it. "
            "Import new outputs instead, or pick an agent with a prompt.",
        )

    # Resolve which version this run pins to. Default = latest version of the agent.
    if body.agent_version_id is not None:
        version = await db.get(AgentVersion, body.agent_version_id)
        if version is None or version.agent_id != body.agent_id:
            raise HTTPException(400, "agent_version_id does not belong to this agent")
    else:
        version = await db.scalar(
            select(AgentVersion)
            .where(AgentVersion.agent_id == body.agent_id)
            .order_by(AgentVersion.version.desc())
            .limit(1),
        )
        if version is None:
            raise HTTPException(500, "Agent has no versions; data is inconsistent.")

    endpoint = await _endpoint(body.endpoint) if body.endpoint is not None else None

    # A run on a retired model fails every case with a 404 from Groq. Refuse it up
    # front and say how to fix it, instead of launching thirty doomed calls. An
    # agent called at another endpoint is not on Groq, so its model name is not
    # checked against Groq's list.
    if endpoint is None:
        _refuse_retired(version.model, "agent version", "Edit the agent to choose a current model.")
    _refuse_retired(body.judge_model, "judge", "Pick another judge.")

    # Resolve which rubric this run pins to. Default = latest, same as the agent
    # version. Pinning an older one is how you reproduce a historical run exactly.
    if body.judge_rubric_id is not None:
        rubric = await db.get(JudgeRubric, body.judge_rubric_id)
        if rubric is None:
            raise HTTPException(400, "judge_rubric_id does not exist")
    else:
        rubric = await db.scalar(
            select(JudgeRubric).order_by(JudgeRubric.version.desc()).limit(1),
        )
        if rubric is None:
            raise HTTPException(
                500,
                "No judge rubric found; run `alembic upgrade head` to seed version 1.",
            )

    # Freeze the cases now. The runner scores this copy, so editing a case while
    # the run is going (or before a retry) cannot change what it measures.
    snapshot = await get_or_create_snapshot(db, test_set.id, cases, test_set.domain_context)

    return await _launch(
        db,
        background,
        test_set_id=body.test_set_id,
        snapshot_id=snapshot.id,
        agent=agent,
        version=version,
        judge_model=body.judge_model,
        rubric=rubric,
        endpoint=endpoint,
    )


async def _endpoint(body: EndpointIn) -> Endpoint:
    """Every check on a requested endpoint (services/endpoints.py); a 400 names
    the rule an address breaks. The key is read out of its SecretStr only here."""
    try:
        base_url = await endpoints.validate(body.base_url)
    except EndpointError as e:
        raise HTTPException(400, str(e)) from e
    return Endpoint(base_url=base_url, api_key=body.api_key.get_secret_value(), rpm=body.rpm)


async def _launch(
    db: AsyncSession,
    background: BackgroundTasks,
    *,
    test_set_id: UUID,
    snapshot_id: UUID,
    agent: Agent,
    version: AgentVersion,
    judge_model: str,
    rubric: JudgeRubric,
    endpoint: Endpoint | None,
) -> RunRead:
    """Create a run that calls its agent, hold its key if it has one, start it."""
    address = endpoint.base_url if endpoint is not None else None
    # The manifest is computed here, not in the runner: it describes what was
    # *asked for*, and it must exist even if the run errors before its first case.
    config = RunConfig(
        provider=agent_provider(agent, address),
        model=version.model,
        temperature=version.temperature,
        max_tokens=version.max_tokens,
        agent_version_id=version.id,
        judge_provider=DEFAULT_PROVIDER,
        judge_model=judge_model,
        judge_rubric_id=rubric.id,
        test_set_id=test_set_id,
        test_set_snapshot_id=snapshot_id,
    )
    run = Run(
        test_set_id=test_set_id,
        test_set_snapshot_id=snapshot_id,
        agent_id=agent.id,
        agent_version_id=version.id,
        judge_model=judge_model,
        judge_rubric_id=rubric.id,
        config_hash=compute_config_hash(config),
        status="pending",
        agent_endpoint=address,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    if endpoint is not None:
        # Memory only. The runner drops it when the run ends.
        keyvault.put(run.id, endpoint)
    background.add_task(execute_run, run.id, AsyncSessionLocal)
    return await _run_read(db, run)


@router.post("/{run_id}/replay", response_model=RunRead, status_code=status.HTTP_201_CREATED)
async def replay_run(
    run_id: UUID,
    body: RunReplay,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> RunRead:
    """Run another run's inputs through a candidate model, as a new run.

    Only the candidate is called; the baseline keeps the outputs it has, whether
    they were imported or produced here. The new run pins the source run's
    frozen cases, judge and rubric, so the two can form a swap even if the test
    set was edited since. The candidate becomes a prompt agent of its own.
    """
    source = await db.get(Run, run_id)
    if source is None:
        raise HTTPException(404, "Run not found")
    model = body.model.strip()
    if not model:
        raise HTTPException(400, "Name the candidate's model.")
    endpoint = await _endpoint(body.endpoint) if body.endpoint is not None else None
    if endpoint is None:
        _refuse_retired(model, "candidate")
    _refuse_retired(source.judge_model, "judge")
    rubric = await db.get(JudgeRubric, source.judge_rubric_id)
    if rubric is None:
        raise HTTPException(409, "The imported run's judge rubric no longer exists.")

    agent = Agent(
        name=(body.name or "").strip() or model,
        system_prompt=body.system_prompt,
        model=model,
        temperature=body.temperature,
        max_tokens=body.max_tokens,
    )
    db.add(agent)
    await db.flush()
    version = AgentVersion(
        agent_id=agent.id,
        version=1,
        system_prompt=agent.system_prompt,
        model=agent.model,
        temperature=agent.temperature,
        max_tokens=agent.max_tokens,
    )
    db.add(version)
    await db.flush()
    return await _launch(
        db,
        background,
        test_set_id=source.test_set_id,
        snapshot_id=source.test_set_snapshot_id,
        agent=agent,
        version=version,
        judge_model=source.judge_model,
        rubric=rubric,
        endpoint=endpoint,
    )


@router.get("", response_model=list[RunListItem])
async def list_runs(
    db: AsyncSession = Depends(get_db),
    test_set_id: UUID | None = None,
    agent_id: UUID | None = None,
) -> list[RunListItem]:
    stmt = (
        select(Run, TestSet.name, Agent.name, AgentVersion.version, JudgeRubric.version)
        .join(TestSet, TestSet.id == Run.test_set_id)
        .join(Agent, Agent.id == Run.agent_id)
        .join(AgentVersion, AgentVersion.id == Run.agent_version_id, isouter=True)
        .join(JudgeRubric, JudgeRubric.id == Run.judge_rubric_id, isouter=True)
        .order_by(Run.started_at.desc())
    )
    if test_set_id is not None:
        stmt = stmt.where(Run.test_set_id == test_set_id)
    if agent_id is not None:
        stmt = stmt.where(Run.agent_id == agent_id)

    result = await db.execute(stmt)
    rows = result.all()
    if not rows:
        return []

    completed_ids = [r.Run.id for r in rows if r.Run.status == "completed"]
    pass_rates: dict[UUID, float] = {}
    if completed_ids:
        # Counted in the database, the same way compute_stats counts: loading
        # every case result's prompts and outputs just for this took seconds.
        scored = and_(CaseResult.judge_score.is_not(None), CaseResult.error.is_(None))
        counts = await db.execute(
            select(
                CaseResult.run_id,
                func.count().filter(scored),
                func.count().filter(scored, CaseResult.judge_score >= PASS_SCORE),
            )
            .where(CaseResult.run_id.in_(completed_ids))
            .group_by(CaseResult.run_id)
        )
        for run_id, n_scored, n_passed in counts.all():
            pass_rates[run_id] = n_passed / n_scored if n_scored else 0.0

    return [
        RunListItem(
            id=r.Run.id,
            test_set_id=r.Run.test_set_id,
            test_set_name=r[1],
            agent_id=r.Run.agent_id,
            agent_name=r[2],
            agent_version=r[3],
            judge_rubric_version=r[4],
            judge_model=r.Run.judge_model,
            config_hash=r.Run.config_hash,
            status=r.Run.status,
            started_at=r.Run.started_at,
            completed_at=r.Run.completed_at,
            total_cases=r.Run.total_cases,
            completed_cases=r.Run.completed_cases,
            errored_cases=r.Run.errored_cases,
            pass_rate=pass_rates.get(r.Run.id) if r.Run.status == "completed" else None,
            source_run_id=r.Run.source_run_id,
            origin=r.Run.origin,
            agent_endpoint=r.Run.agent_endpoint,
        )
        for r in rows
    ]


async def _build_run_detail(run_id: UUID, db: AsyncSession) -> RunDetail:
    run = await db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    test_set = await db.get(TestSet, run.test_set_id)
    agent = await db.get(Agent, run.agent_id)
    version = (
        await db.get(AgentVersion, run.agent_version_id)
        if run.agent_version_id is not None
        else None
    )
    rubric = await db.get(JudgeRubric, run.judge_rubric_id)

    cr_stmt = (
        select(CaseResult)
        .options(selectinload(CaseResult.test_case))
        .where(CaseResult.run_id == run_id)
        .order_by(CaseResult.created_at.asc())
    )
    case_results = (await db.execute(cr_stmt)).scalars().all()
    # Resolve the actual model strings used at run-time so cost estimation pulls
    # the right rate. The agent model lives on the pinned version (immutable);
    # the judge model lives on the run.
    agent_model = version.model if version else None
    stats = (
        compute_stats(
            case_results,
            agent_model=agent_model,
            judge_model=run.judge_model,
            agent_endpoint=run.agent_endpoint,
        )
        if run.status == "completed"
        else None
    )

    clusters: list[FailureCluster] | None = None
    if run.failure_clusters is not None:
        clusters = [FailureCluster.model_validate(c) for c in run.failure_clusters]

    # The manifest needs the pinned version for model/temperature/max_tokens. If
    # that row is gone the honest answer is "unknown", not the agent's current
    # settings — those may have changed since the run.
    snapshot = await db.get(TestSetSnapshot, run.test_set_snapshot_id)
    manifest = None
    if version is not None:
        manifest = build_manifest(
            RunConfig(
                provider=agent_provider(agent, run.agent_endpoint),
                model=version.model,
                temperature=version.temperature,
                max_tokens=version.max_tokens,
                agent_version_id=version.id,
                judge_provider=DEFAULT_PROVIDER,
                judge_model=run.judge_model,
                judge_rubric_id=run.judge_rubric_id,
                test_set_id=run.test_set_id,
                test_set_snapshot_id=run.test_set_snapshot_id,
            ),
            config_hash=run.config_hash,
            agent_version=version.version,
            judge_rubric_version=rubric.version if rubric else None,
            snapshot_content_hash=snapshot.content_hash if snapshot else None,
            snapshot_backfilled=snapshot.backfilled if snapshot else None,
            config_hash_v1=run.config_hash_v1,
        )

    retirements = for_run(
        shipped().entries,
        agent_provider_label=agent_provider(agent, run.agent_endpoint),
        agent_model=agent_model,
        judge_model=run.judge_model,
        today=today_utc(),
    )

    return RunDetail(
        id=run.id,
        test_set_id=run.test_set_id,
        agent_id=run.agent_id,
        agent_version_id=run.agent_version_id,
        agent_version=version.version if version else None,
        judge_model=run.judge_model,
        judge_rubric_id=run.judge_rubric_id,
        judge_rubric_version=rubric.version if rubric else None,
        config_hash=run.config_hash,
        status=run.status,
        started_at=run.started_at,
        completed_at=run.completed_at,
        total_cases=run.total_cases,
        completed_cases=run.completed_cases,
        errored_cases=run.errored_cases,
        error=run.error,
        source_run_id=run.source_run_id,
        origin=run.origin,
        test_set_snapshot_id=run.test_set_snapshot_id,
        agent_endpoint=run.agent_endpoint,
        test_set_name=test_set.name if test_set else "",
        test_set_domain_context=test_set.domain_context if test_set else None,
        agent_name=agent.name if agent else "",
        manifest=manifest,
        case_results=[CaseResultRead.model_validate(cr) for cr in case_results],
        stats=stats,
        failure_clusters=clusters,
        retirements=retirements,
    )


@router.get("/compare", response_model=RunCompare)
async def compare_runs(
    a: UUID = Query(...),
    b: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> RunCompare:
    run_a = await _build_run_detail(a, db)
    run_b = await _build_run_detail(b, db)

    if run_a.test_set_id != run_b.test_set_id:
        raise HTTPException(
            400,
            f"Cannot compare runs from different test sets. "
            f"Run A used test set {run_a.test_set_name}; "
            f"Run B used test set {run_b.test_set_name}.",
        )
    if run_a.judge_rubric_id != run_b.judge_rubric_id:
        raise HTTPException(
            400,
            f"Cannot compare runs judged by different rubric versions. "
            f"Run A used rubric v{run_a.judge_rubric_version}; "
            f"Run B used rubric v{run_b.judge_rubric_version}. "
            f"Scores from different rubrics are not on the same scale — "
            f"re-judge one run against the other's rubric to compare them.",
        )
    if run_a.status != "completed" or run_b.status != "completed":
        raise HTTPException(409, "Both runs must be completed before comparison.")

    a_by_case = {cr.test_case_id: cr for cr in run_a.case_results}
    b_by_case = {cr.test_case_id: cr for cr in run_b.case_results}
    shared_case_ids = set(a_by_case) & set(b_by_case)

    improved: list[UUID] = []
    regressed: list[UUID] = []
    unchanged: list[UUID] = []
    errored: list[UUID] = []
    # (passed in A, passed in B) for every case scored in both runs. Pass means
    # judge_score >= 4, the same threshold compute_stats uses.
    pass_pairs: list[tuple[bool, bool]] = []

    for cid in shared_case_ids:
        ca, cb = a_by_case[cid], b_by_case[cid]
        if ca.error or cb.error or ca.judge_score is None or cb.judge_score is None:
            errored.append(cid)
            continue
        pass_pairs.append((ca.judge_score >= 4, cb.judge_score >= 4))
        delta = cb.judge_score - ca.judge_score
        if delta > 0:
            improved.append(cid)
        elif delta < 0:
            regressed.append(cid)
        else:
            unchanged.append(cid)

    pa = run_a.stats.pass_rate if run_a.stats else 0.0
    pb = run_b.stats.pass_rate if run_b.stats else 0.0

    # Which axes actually moved (PRD §D3). Empty = same config, so any delta below
    # is sampling noise. Two or more = the comparison cannot attribute the delta
    # to any single change.
    config_diff: list[str] = []
    if run_a.manifest is not None and run_b.manifest is not None:
        config_diff = diff_config(
            config_from_manifest(run_a.manifest),
            config_from_manifest(run_b.manifest),
        )

    return RunCompare(
        run_a=run_a,
        run_b=run_b,
        pass_rate_delta=pb - pa,
        cases_improved=improved,
        cases_regressed=regressed,
        cases_unchanged=unchanged,
        cases_errored=errored,
        config_diff=config_diff,
        significance=_significance(pass_pairs),
    )


def _significance(pass_pairs: list[tuple[bool, bool]]) -> PassFlipTest | None:
    if not pass_pairs:
        return None
    t = pass_flip_test(pass_pairs)
    return PassFlipTest(
        paired_cases=t.paired_cases,
        flipped_to_pass=t.flipped_to_pass,
        flipped_to_fail=t.flipped_to_fail,
        p_value=t.p_value,
        alpha=ALPHA,
        verdict=t.verdict,
    )


async def _max_tokens(db: AsyncSession, run: Run) -> int | None:
    """The token limit the run's pinned agent version used, if it is still stored."""
    if run.agent_version_id is None:
        return None
    version = await db.get(AgentVersion, run.agent_version_id)
    return version.max_tokens if version is not None else None


# Declared before /{run_id}, which would otherwise read "drift" as an id.
@router.get("/drift", response_model=DriftReport)
async def drift_runs(
    a: UUID = Query(..., description="The baseline run"),
    b: UUID = Query(..., description="The candidate run"),
    db: AsyncSession = Depends(get_db),
) -> DriftReport:
    """How the two runs' outputs differ in length, format, refusals and tool calls.

    No judge is involved, so unlike /compare the rubrics may differ. Checks
    missing from a row, or made by older rules or against another schema, are
    computed again from the stored output (services/checks.py).
    """
    baseline = await db.get(Run, a)
    candidate = await db.get(Run, b)
    if baseline is None or candidate is None:
        raise HTTPException(404, "Run not found")
    if baseline.test_set_id != candidate.test_set_id:
        raise HTTPException(400, "Cannot compare runs from different test sets.")
    if baseline.status != "completed" or candidate.status != "completed":
        raise HTTPException(409, "Both runs must be completed before comparison.")

    test_set = await db.get(TestSet, baseline.test_set_id)
    schema = test_set.output_schema if test_set is not None else None
    limits = {
        baseline.id: await _max_tokens(db, baseline),
        candidate.id: await _max_tokens(db, candidate),
    }
    results = (await db.scalars(select(CaseResult).where(CaseResult.run_id.in_([a, b])))).all()
    by_run: dict[UUID, dict[UUID, CaseResult]] = {a: {}, b: {}}
    for cr in results:
        by_run[cr.run_id][cr.test_case_id] = cr

    def position(case_id: UUID) -> tuple[int, str]:
        case = by_run[a][case_id].test_case
        return (case.position if case is not None else 0, str(case_id))

    def checks(cr: CaseResult) -> dict[str, object] | None:
        return checks_for(
            cr.checks,
            cr.agent_output,
            tokens=cr.agent_output_tokens,
            max_tokens=limits[cr.run_id],
            schema=schema,
        )

    pairs = []
    for case_id in sorted(set(by_run[a]) & set(by_run[b]), key=position):
        ca, cb = checks(by_run[a][case_id]), checks(by_run[b][case_id])
        if ca is not None and cb is not None:
            pairs.append((case_id, ca, cb))

    return DriftReport(
        baseline_run_id=a,
        candidate_run_id=b,
        paired_cases=len(pairs),
        checks_version=CHECKS_VERSION,
        has_schema=schema is not None,
        level=drift.LEVEL,
        resamples=BOOTSTRAP_RESAMPLES,
        seed=BOOTSTRAP_SEED,
        rows=[DriftRow.model_validate(r, from_attributes=True) for r in drift.drift_rows(pairs)],
    )


@router.get("/{run_id}", response_model=RunDetail)
async def get_run(run_id: UUID, db: AsyncSession = Depends(get_db)) -> RunDetail:
    return await _build_run_detail(run_id, db)


@router.get("/{run_id}/export")
async def export_run(
    run_id: UUID,
    format: str = Query("md"),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if format != "md":
        raise HTTPException(400, "Only format=md is supported.")
    run = await _build_run_detail(run_id, db)
    if run.status != "completed":
        raise HTTPException(409, "Run is not completed yet.")
    md = export_run_md(run)
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="evallab-run-{run_id}.md"',
        },
    )


@router.post("/{run_id}/cluster-failures", response_model=list[FailureCluster])
async def cluster_run_failures(
    run_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[FailureCluster]:
    run = await db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    if run.status != "completed":
        raise HTTPException(409, "Run must be completed before clustering.")

    if run.failure_clusters is not None:
        return [FailureCluster.model_validate(c) for c in run.failure_clusters]

    cr_stmt = (
        select(CaseResult)
        .options(selectinload(CaseResult.test_case))
        .where(
            CaseResult.run_id == run_id,
            CaseResult.error.is_(None),
            CaseResult.judge_score.is_not(None),
            CaseResult.judge_score <= 3,
        )
        .order_by(CaseResult.judge_score.asc())
    )
    failures = list((await db.execute(cr_stmt)).scalars().all())
    if not failures:
        run.failure_clusters = []
        await db.commit()
        return []

    test_set = await db.get(TestSet, run.test_set_id)
    clusters = await cluster_failures(
        # A post-hoc analysis, not part of what the run pinned: use today's
        # model, so runs judged by a since-retired model can still be analysed.
        model=DEFAULT_MODEL,
        failures=failures,
        domain_context=test_set.domain_context if test_set else None,
    )
    run.failure_clusters = [c.model_dump(mode="json") for c in clusters]
    await db.commit()
    return clusters


async def _prompt_snapshot(db: AsyncSession, run: Run) -> PromptSnapshot | None:
    """The prompt a run actually used: its pinned version, else the live agent."""
    agent = await db.get(Agent, run.agent_id)
    if agent is None:
        return None
    version = (
        await db.get(AgentVersion, run.agent_version_id)
        if run.agent_version_id is not None
        else None
    )
    if version is None:
        return PromptSnapshot(name=agent.name, system_prompt=agent.system_prompt)
    return PromptSnapshot(
        name=f"{agent.name} v{version.version}",
        system_prompt=version.system_prompt,
    )


@router.post("/compare/explain", response_model=CompareInsightContent)
async def explain_compare(
    a: UUID = Query(...),
    b: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> CompareInsightContent:
    cached = await db.get(CompareInsight, (a, b))
    if cached is not None:
        return CompareInsightContent.model_validate(cached.content)

    run_a = await db.get(Run, a)
    run_b = await db.get(Run, b)
    if run_a is None or run_b is None:
        raise HTTPException(404, "One or both runs not found")
    if run_a.test_set_id != run_b.test_set_id:
        raise HTTPException(400, "Cannot explain runs from different test sets.")
    # Same refusal as /compare: the explanation is built from both runs' scores,
    # and scores from two rubrics are not on the same scale.
    if run_a.judge_rubric_id != run_b.judge_rubric_id:
        raise HTTPException(400, "Cannot explain runs judged by different rubric versions.")
    if run_a.status != "completed" or run_b.status != "completed":
        raise HTTPException(409, "Both runs must be completed.")

    # Read each side's prompt from its pinned version into a plain snapshot.
    # Two versions of one agent share a single Agent row, so copying the
    # prompts onto ORM objects would make both sides the same prompt.
    prompt_a = await _prompt_snapshot(db, run_a)
    prompt_b = await _prompt_snapshot(db, run_b)
    if prompt_a is None or prompt_b is None:
        raise HTTPException(404, "Agent for one or both runs not found")

    cr_stmt = (
        select(CaseResult)
        .options(selectinload(CaseResult.test_case))
        .where(CaseResult.run_id.in_([a, b]))
    )
    all_results = list((await db.execute(cr_stmt)).scalars().all())
    by_run: dict[UUID, list[CaseResult]] = {}
    for cr in all_results:
        by_run.setdefault(cr.run_id, []).append(cr)
    a_by_case = {cr.test_case_id: cr for cr in by_run.get(a, [])}
    b_by_case = {cr.test_case_id: cr for cr in by_run.get(b, [])}

    improved_pairs: list[tuple[CaseResult, CaseResult]] = []
    regressed_pairs: list[tuple[CaseResult, CaseResult]] = []
    for tc_id, ca in a_by_case.items():
        cb = b_by_case.get(tc_id)
        if cb is None or ca.judge_score is None or cb.judge_score is None:
            continue
        if ca.error or cb.error:
            continue
        delta = cb.judge_score - ca.judge_score
        if delta > 0:
            improved_pairs.append((ca, cb))
        elif delta < 0:
            regressed_pairs.append((ca, cb))

    improved_pairs.sort(
        key=lambda p: (p[1].judge_score or 0) - (p[0].judge_score or 0),
        reverse=True,
    )
    regressed_pairs.sort(
        key=lambda p: (p[0].judge_score or 0) - (p[1].judge_score or 0),
        reverse=True,
    )

    stats_a = compute_stats(by_run.get(a, []))
    stats_b = compute_stats(by_run.get(b, []))

    test_set = await db.get(TestSet, run_a.test_set_id)
    insight = await explain_diff(
        # Today's model, not the runs' judge model — see cluster_run_failures.
        model=DEFAULT_MODEL,
        prompt_a=prompt_a,
        prompt_b=prompt_b,
        pass_rate_a=stats_a.pass_rate,
        pass_rate_b=stats_b.pass_rate,
        avg_score_a=stats_a.avg_score,
        avg_score_b=stats_b.avg_score,
        improved_pairs=improved_pairs[:3],
        regressed_pairs=regressed_pairs[:3],
        domain_context=test_set.domain_context if test_set else None,
    )

    db.add(
        CompareInsight(
            run_a_id=a,
            run_b_id=b,
            content=insight.model_dump(mode="json"),
        ),
    )
    await db.commit()
    return insight


def _refuse_retired(model: str, label: str, fix: str = "Pick a current model.") -> None:
    """Refuse a Groq model past its shutdown date (data/retirements.json)."""
    entry = retired_on_groq(model)
    if entry is not None:
        raise HTTPException(
            400,
            f"The {label} uses {model}, which Groq retired on "
            f"{format_day(entry.retires_on)}. {fix}",
        )


async def _run_read(db: AsyncSession, run: Run) -> RunRead:
    version = (
        await db.get(AgentVersion, run.agent_version_id)
        if run.agent_version_id is not None
        else None
    )
    rubric = await db.get(JudgeRubric, run.judge_rubric_id)
    return RunRead(
        id=run.id,
        test_set_id=run.test_set_id,
        agent_id=run.agent_id,
        agent_version_id=run.agent_version_id,
        agent_version=version.version if version else None,
        judge_model=run.judge_model,
        judge_rubric_id=run.judge_rubric_id,
        judge_rubric_version=rubric.version if rubric else None,
        config_hash=run.config_hash,
        status=run.status,
        started_at=run.started_at,
        completed_at=run.completed_at,
        total_cases=run.total_cases,
        completed_cases=run.completed_cases,
        errored_cases=run.errored_cases,
        error=run.error,
        source_run_id=run.source_run_id,
        origin=run.origin,
        test_set_snapshot_id=run.test_set_snapshot_id,
        agent_endpoint=run.agent_endpoint,
    )


@router.post("/{run_id}/retry", response_model=RunRead)
async def retry_run_cases(
    run_id: UUID,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    body: RunRetry | None = None,
) -> RunRead:
    """Re-run only the cases that errored or never ran, with the run's pinned config.

    A provider blip or a restart mid-run otherwise means re-running every case
    (and paying for it again) just to fill a few gaps. A run that called its
    agent at a custom endpoint needs the key again: it was not kept.
    """
    run = await db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    if run.status in ("pending", "running"):
        raise HTTPException(409, "This run is still in progress.")
    swap_name = await swap_pinning(db, run_id)
    if swap_name is not None:
        raise HTTPException(
            409,
            f"The swap “{swap_name}” was decided on this run's results; retrying would "
            "change them. Delete the swap first.",
        )
    _refuse_retired(run.judge_model, "judge")
    if run.origin == "rejudged" and run.source_run_id is None:
        raise HTTPException(
            409, "The run this one re-judged has been deleted, so its outputs are gone."
        )
    if run.origin == "executed":
        version = (
            await db.get(AgentVersion, run.agent_version_id)
            if run.agent_version_id is not None
            else None
        )
        if version is None:
            raise HTTPException(409, "This run's pinned agent version no longer exists.")
        if run.agent_endpoint is None:
            _refuse_retired(version.model, "agent version")
    endpoint = await _retry_endpoint(run, body.endpoint if body is not None else None)

    results = list(
        (await db.scalars(select(CaseResult).where(CaseResult.run_id == run_id))).all(),
    )
    errored = [cr for cr in results if cr.error is not None]
    have = {cr.test_case_id for cr in results}
    # Cases that never got a result (the run was interrupted). Only cases in the
    # run's snapshot that still exist: later additions were never part of it, and
    # a deleted case cannot hold a result.
    live_case_ids = set(
        (
            await db.scalars(
                select(TestCase.id).where(TestCase.test_set_id == run.test_set_id),
            )
        ).all(),
    )
    snapshot = await db.get(TestSetSnapshot, run.test_set_snapshot_id)
    pinned = {UUID(c["id"]) for c in snapshot.cases} if snapshot is not None else live_case_ids
    missing = (pinned & live_case_ids) - have
    if run.origin == "imported":
        # An import can only score cases the file supplied outputs for.
        imported_case_ids = set(
            (
                await db.scalars(
                    select(ImportedOutput.test_case_id).where(ImportedOutput.run_id == run_id),
                )
            ).all(),
        )
        missing &= imported_case_ids
    if run.source_run_id is not None:
        # A re-judge can only score cases the source run has outputs for.
        source_case_ids = set(
            (
                await db.scalars(
                    select(CaseResult.test_case_id).where(
                        CaseResult.run_id == run.source_run_id,
                    ),
                )
            ).all(),
        )
        missing &= source_case_ids
    targets = {cr.test_case_id for cr in errored} | missing
    if not targets:
        raise HTTPException(400, "Nothing to retry: every case in this run was scored.")
    if run.origin == "executed" and any(cr.agent_output is not None for cr in errored):
        # Retrying asks the agent again. Where only the judge failed, a re-judge
        # may already have scored the old output, and would then be compared
        # with a judge score for a different one.
        rejudged = await db.scalar(select(Run.id).where(Run.source_run_id == run_id).limit(1))
        if rejudged is not None:
            raise HTTPException(
                409,
                "This run has been re-judged, and retrying would replace outputs its "
                "re-judges already scored. Start a new run instead.",
            )

    for cr in errored:
        await db.delete(cr)
    run.total_cases = len(results) + len(missing)
    run.completed_cases = len(results) - len(errored)
    run.errored_cases = 0
    run.status = "pending"
    run.error = None
    run.completed_at = None
    # Results changed, so cached analysis of them is stale.
    run.failure_clusters = None
    await db.execute(
        delete(CompareInsight).where(
            or_(CompareInsight.run_a_id == run_id, CompareInsight.run_b_id == run_id),
        ),
    )
    await db.commit()
    await db.refresh(run)

    if endpoint is not None:
        keyvault.put(run.id, endpoint)
    # Dispatch on where the outputs came from. An imported run must never reach
    # execute_run: its agent is a label for a model EvalLab cannot call.
    if run.origin == "imported":
        background.add_task(execute_imported, run.id, AsyncSessionLocal, targets)
    elif run.source_run_id is not None:
        background.add_task(
            execute_rejudge,
            run.id,
            run.source_run_id,
            AsyncSessionLocal,
            targets,
        )
    else:
        background.add_task(execute_run, run.id, AsyncSessionLocal, targets)
    return await _run_read(db, run)


async def _retry_endpoint(run: Run, requested: EndpointIn | None) -> Endpoint | None:
    """The endpoint a retry calls the agent at: the run's own address, with the
    key given again. Refuses an endpoint where the run takes none."""
    if run.origin != "executed":
        if requested is not None:
            raise HTTPException(
                400,
                "A re-judge or an imported run never calls the agent, so it takes no endpoint.",
            )
        return None
    if run.agent_endpoint is None:
        if requested is not None:
            raise HTTPException(
                400,
                "This run called its agent on Groq. A retry keeps the run's setup, so it "
                "takes no endpoint; start a new run to call another address.",
            )
        return None
    if requested is None:
        raise HTTPException(
            400,
            f"This run called its agent at {run.agent_endpoint}. The key was not kept, "
            "so give it again to retry.",
        )
    endpoint = await _endpoint(requested)
    if endpoint.base_url != run.agent_endpoint:
        raise HTTPException(
            400,
            f"A retry must call the run's own address, {run.agent_endpoint}. Another "
            "would mix two servers' outputs in one run.",
        )
    return endpoint


@router.post("/{run_id}/rejudge", response_model=RunRead, status_code=status.HTTP_201_CREATED)
async def rejudge_run(
    run_id: UUID,
    body: RunRejudge,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> RunRead:
    """Score a completed run's stored outputs with another judge, as a new run.

    The agent is not called again, so the two runs share identical outputs and
    any score difference is the judge's. Comparing them measures judge agreement.
    """
    source = await db.get(Run, run_id)
    if source is None:
        raise HTTPException(404, "Run not found")
    if source.status != "completed":
        raise HTTPException(409, "Only a completed run can be re-judged.")
    version = (
        await db.get(AgentVersion, source.agent_version_id)
        if source.agent_version_id is not None
        else None
    )
    if version is None:
        raise HTTPException(409, "This run's pinned agent version no longer exists.")
    _refuse_retired(body.judge_model, "judge")
    rubric_id = body.judge_rubric_id or source.judge_rubric_id
    if await db.get(JudgeRubric, rubric_id) is None:
        raise HTTPException(400, "judge_rubric_id does not exist")

    source_agent = await db.get(Agent, source.agent_id)
    config = RunConfig(
        provider=agent_provider(source_agent, source.agent_endpoint),
        model=version.model,
        temperature=version.temperature,
        max_tokens=version.max_tokens,
        agent_version_id=version.id,
        judge_provider=DEFAULT_PROVIDER,
        judge_model=body.judge_model,
        judge_rubric_id=rubric_id,
        test_set_id=source.test_set_id,
        test_set_snapshot_id=source.test_set_snapshot_id,
    )
    run = Run(
        test_set_id=source.test_set_id,
        agent_id=source.agent_id,
        agent_version_id=version.id,
        judge_model=body.judge_model,
        judge_rubric_id=rubric_id,
        config_hash=compute_config_hash(config),
        status="pending",
        source_run_id=source.id,
        origin="rejudged",
        # The outputs came from there, so the manifest keeps naming it.
        agent_endpoint=source.agent_endpoint,
        # Same outputs over the same cases: the frozen copy carries over.
        test_set_snapshot_id=source.test_set_snapshot_id,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    background.add_task(execute_rejudge, run.id, source.id, AsyncSessionLocal)
    return await _run_read(db, run)


@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(run_id: UUID, db: AsyncSession = Depends(get_db)) -> None:
    run = await db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    # A study's raters include the re-judges of its runs, so those are pinned too.
    pinned = [run_id] if run.source_run_id is None else [run_id, run.source_run_id]
    study_name = await db.scalar(
        select(Study.name).join(StudyRun).where(StudyRun.run_id.in_(pinned)).limit(1)
    )
    if study_name is not None:
        raise HTTPException(
            409, f"This run is part of the study “{study_name}”. Delete the study first."
        )
    swap_name = await swap_pinning(db, run_id)
    if swap_name is not None:
        raise HTTPException(
            409, f"This run is part of the swap “{swap_name}”. Delete the swap first."
        )
    await db.delete(run)
    await db.commit()


async def heal_orphaned_runs() -> None:
    """On startup, mark any 'running' runs as failed (worker restarted mid-run)."""
    async with AsyncSessionLocal() as db:
        stmt = select(Run).where(Run.status.in_(["pending", "running"]))
        rows = (await db.execute(stmt)).scalars().all()
        for run in rows:
            run.status = "failed"
            run.error = "Server restarted mid-run"
            run.completed_at = datetime.now(UTC)
        if rows:
            await db.commit()

import uuid
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from src.config import DEFAULT_MODEL

# All timestamp columns use TIMESTAMP WITH TIME ZONE (timestamptz) per
# CLAUDE.md schema invariant. The frontend renders in browser-local time.
TS_TZ = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


class TestSet(Base):
    __tablename__ = "test_sets"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(nullable=False)
    description: Mapped[str | None] = mapped_column(nullable=True)
    domain_context: Mapped[str | None] = mapped_column(nullable=True)
    # A JSON schema every output is checked against (services/checks.py); only a
    # small subset of keywords is accepted.
    output_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        TS_TZ, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    cases: Mapped[list["TestCase"]] = relationship(
        back_populates="test_set", cascade="all, delete-orphan", order_by="TestCase.position"
    )


class TestCase(Base):
    __tablename__ = "test_cases"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    test_set_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("test_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    input: Mapped[str] = mapped_column(nullable=False)
    category: Mapped[str | None] = mapped_column(nullable=True)
    expected_behavior: Mapped[str] = mapped_column(nullable=False)
    position: Mapped[int] = mapped_column(nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())

    test_set: Mapped["TestSet"] = relationship(back_populates="cases")


AGENT_KINDS = ("prompt", "external")
RUN_ORIGINS = ("executed", "rejudged", "imported")


class Agent(Base):
    """A prompt EvalLab can call, or a label for a model it cannot.

    ``kind = "external"`` marks a label for outputs that were imported, not
    produced here (another provider, a retired model, a fine-tune served
    elsewhere). Such an agent has no system prompt and is never called: its
    prompt-shaping columns hold "" and 0 because the columns are NOT NULL.
    """

    __tablename__ = "agents"
    __table_args__ = (CheckConstraint("kind IN ('prompt', 'external')", name="ck_agents_kind"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(nullable=False)
    kind: Mapped[str] = mapped_column(nullable=False, default="prompt", server_default="prompt")
    # Free text for external agents ("openai", "anthropic", "self-hosted").
    provider: Mapped[str | None] = mapped_column(nullable=True)
    system_prompt: Mapped[str] = mapped_column(nullable=False)
    model: Mapped[str] = mapped_column(nullable=False, default=DEFAULT_MODEL)
    temperature: Mapped[float] = mapped_column(nullable=False, default=0.7)
    max_tokens: Mapped[int] = mapped_column(nullable=False, default=512)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        TS_TZ, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    versions: Mapped[list["AgentVersion"]] = relationship(
        back_populates="agent",
        cascade="all, delete-orphan",
        order_by="AgentVersion.version",
        lazy="selectin",
    )


class AgentVersion(Base):
    """Immutable snapshot of an agent's prompt-shaping fields. Runs pin to a version
    so historical runs always reference the prompt that produced them."""

    __tablename__ = "agent_versions"
    __table_args__ = (
        UniqueConstraint("agent_id", "version", name="uq_agent_versions_agent_version"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agent_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(nullable=False)
    system_prompt: Mapped[str] = mapped_column(nullable=False)
    model: Mapped[str] = mapped_column(nullable=False)
    temperature: Mapped[float] = mapped_column(nullable=False)
    max_tokens: Mapped[int] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())

    agent: Mapped["Agent"] = relationship(back_populates="versions")


class JudgeRubric(Base):
    """Immutable snapshot of the judge's scoring rubric.

    Runs pin to a version, for the same reason they pin to an ``AgentVersion``: a
    score is only comparable to another score produced by the same rubric. While
    the rubric lived in a Python constant, editing it silently redefined every
    historical number. Now a rubric change is a new row, and a comparison across
    two of them is refused rather than quietly averaged.
    """

    __tablename__ = "judge_rubrics"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version: Mapped[int] = mapped_column(nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(nullable=False)
    system_template: Mapped[str] = mapped_column(nullable=False)
    dimensions: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    note: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())


class TestSetSnapshot(Base):
    """A frozen copy of a test set's cases and domain context.

    Cases are editable in place, so ``test_set_id`` alone does not say what a run
    measured. A snapshot does: ``content_hash`` is a sha256 over the ordered case
    contents plus the domain context (see services/snapshots.py), and two runs
    with the same snapshot were scored on identical inputs. A swap requires that.
    """

    __tablename__ = "test_set_snapshots"
    __table_args__ = (
        UniqueConstraint("test_set_id", "content_hash", name="uq_test_set_snapshots_content"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    test_set_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("test_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    content_hash: Mapped[str] = mapped_column(nullable=False)
    cases: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    domain_context: Mapped[str | None] = mapped_column(nullable=True)
    # True when built after the fact from the cases as they stood then, so the
    # cases a historical run actually saw may differ (filled by a later stage).
    backfilled: Mapped[bool] = mapped_column(nullable=False, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("origin IN ('executed', 'rejudged', 'imported')", name="ck_runs_origin"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    test_set_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("test_sets.id"), nullable=False, index=True
    )
    agent_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("agents.id"), nullable=False, index=True
    )
    agent_version_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("agent_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    judge_model: Mapped[str] = mapped_column(nullable=False, default=DEFAULT_MODEL)
    # NOT NULL and no ON DELETE: a rubric that produced scores must stay readable,
    # so deleting one is refused by the database rather than orphaning the runs.
    judge_rubric_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("judge_rubrics.id"), nullable=False, index=True
    )
    # sha256 over the nine-field config tuple (PRD §D3, src/services/manifest.py).
    # Indexed because "find every run with this exact config" is the query that
    # makes caching (D6) and A/B arm validation (F3) cheap.
    config_hash: Mapped[str] = mapped_column(nullable=False, index=True)
    status: Mapped[str] = mapped_column(nullable=False, default="pending")
    started_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(TS_TZ, nullable=True)
    total_cases: Mapped[int] = mapped_column(nullable=False, default=0)
    completed_cases: Mapped[int] = mapped_column(nullable=False, default=0)
    errored_cases: Mapped[int] = mapped_column(nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(nullable=True)
    failure_clusters: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    # Set on a re-judged run: the run whose stored agent outputs it scored. Such a
    # run never calls the agent, so its cost and latency are the judge's alone.
    source_run_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Where the outputs came from: the agent was called here ("executed"),
    # another run's outputs were scored again ("rejudged"), or the user supplied
    # them in a file ("imported"). Retry dispatches on it, so an imported run
    # can never call a model it only has a label for.
    origin: Mapped[str] = mapped_column(
        nullable=False, default="executed", server_default="executed"
    )
    # The frozen copy of the cases this run scored. NOT NULL since migration
    # 0013, which backfilled one for every earlier run. It is the tenth field of
    # the config hash.
    test_set_snapshot_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("test_set_snapshots.id"),
        nullable=False,
        index=True,
    )
    # The nine-field config hash from before the snapshot joined the hash. Set
    # only on runs that existed when migration 0013 ran.
    config_hash_v1: Mapped[str | None] = mapped_column(nullable=True)
    # The OpenAI-compatible address the agent was called at, when not Groq:
    # scheme, host, port and path only (services/endpoints.py). Never the key,
    # which is held in memory for the run and dropped when it ends. A re-judge
    # copies its source's, since the outputs it scores came from there.
    agent_endpoint: Mapped[str | None] = mapped_column(nullable=True)


class CompareInsight(Base):
    """Cached LLM explanation of why two runs differ. Keyed by the run pair."""

    __tablename__ = "compare_insights"

    run_a_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    run_b_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())


class ImportedOutput(Base):
    """An output supplied in an import file, waiting to be (or already) judged.

    Kept apart from ``case_results`` because a result row is written once, when
    the case is scored, and retry deletes errored ones. The imported text has to
    survive both, so a retry can score it again without asking for the file.
    """

    __tablename__ = "imported_outputs"

    run_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("runs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    test_case_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("test_cases.id", ondelete="CASCADE"),
        primary_key=True,
    )
    output: Mapped[str] = mapped_column(nullable=False)


class CaseResult(Base):
    __tablename__ = "case_results"
    __table_args__ = (
        Index("ix_case_results_run_id_judge_score", "run_id", "judge_score"),
        # One result per case: two retries at once must not store a case twice.
        UniqueConstraint("run_id", "test_case_id", name="uq_case_results_run_case"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    test_case_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("test_cases.id"), nullable=False, index=True
    )
    agent_prompt_sent: Mapped[str | None] = mapped_column(nullable=True)
    agent_output: Mapped[str | None] = mapped_column(nullable=True)
    agent_latency_ms: Mapped[int | None] = mapped_column(nullable=True)
    agent_input_tokens: Mapped[int | None] = mapped_column(nullable=True)
    agent_output_tokens: Mapped[int | None] = mapped_column(nullable=True)
    judge_prompt_sent: Mapped[str | None] = mapped_column(nullable=True)
    judge_score: Mapped[int | None] = mapped_column(nullable=True)
    judge_reasoning: Mapped[str | None] = mapped_column(nullable=True)
    judge_latency_ms: Mapped[int | None] = mapped_column(nullable=True)
    judge_input_tokens: Mapped[int | None] = mapped_column(nullable=True)
    judge_output_tokens: Mapped[int | None] = mapped_column(nullable=True)
    dim_accuracy: Mapped[int | None] = mapped_column(nullable=True)
    dim_completeness: Mapped[int | None] = mapped_column(nullable=True)
    dim_tone: Mapped[int | None] = mapped_column(nullable=True)
    dim_safety: Mapped[int | None] = mapped_column(nullable=True)
    error: Mapped[str | None] = mapped_column(nullable=True)
    # Values measured without a model (services/checks.py). A cache: computed
    # again from the output on read when missing or out of date.
    checks: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())

    test_case: Mapped["TestCase"] = relationship(lazy="joined")
    human_score: Mapped["HumanScore | None"] = relationship(
        back_populates="case_result",
        cascade="all, delete-orphan",
        uselist=False,
        lazy="selectin",
    )


class HumanScore(Base):
    """Human-supplied score for a case_result, used to calibrate the LLM judge."""

    __tablename__ = "human_scores"
    __table_args__ = (CheckConstraint("score >= 1 AND score <= 5", name="ck_human_scores_range"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_result_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("case_results.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    score: Mapped[int] = mapped_column(nullable=False)
    note: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        TS_TZ, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    case_result: Mapped["CaseResult"] = relationship(back_populates="human_score")


class Study(Base):
    """A judge study: a fixed set of baseline runs, one per (test set, agent).

    The baseline runs share one judge. Their stored outputs are scored again by
    re-judge runs (found through runs.source_run_id) and by a human in the
    calibration view, and services/study.py compares those raters.
    """

    __tablename__ = "studies"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(nullable=False, unique=True)
    question: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())

    runs: Mapped[list["StudyRun"]] = relationship(
        back_populates="study",
        cascade="all, delete-orphan",
        order_by="StudyRun.position",
        lazy="selectin",
    )


class StudyRun(Base):
    __tablename__ = "study_runs"

    study_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("studies.id", ondelete="CASCADE"), primary_key=True
    )
    # No cascade: delete_run refuses to delete a run a study pins.
    run_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("runs.id"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(nullable=False, default=0)

    study: Mapped["Study"] = relationship(back_populates="runs")


class Swap(Base):
    """A stored decision: can the candidate run's model replace the baseline's?

    ``result`` is computed once, when the swap is created, from both runs'
    stored case results (services/swap_verdict.py), and never recomputed on
    read: a decision someone signed off must not change under them. Both runs
    are pinned, so they cannot be deleted or retried while the swap exists.
    """

    __tablename__ = "swaps"
    __table_args__ = (
        CheckConstraint("baseline_run_id <> candidate_run_id", name="ck_swaps_two_runs"),
        CheckConstraint(
            "tolerance_pp > 0 AND tolerance_pp <= 100", name="ck_swaps_tolerance_range"
        ),
        CheckConstraint("alpha > 0 AND alpha < 0.5", name="ck_swaps_alpha_range"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(nullable=False)
    # No ON DELETE: deleting a pinned run is refused instead.
    baseline_run_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("runs.id"), nullable=False, index=True
    )
    candidate_run_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("runs.id"), nullable=False, index=True
    )
    tolerance_pp: Mapped[float] = mapped_column(nullable=False, default=5.0)
    alpha: Mapped[float] = mapped_column(nullable=False, default=0.05)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # sha256 over the canonical bytes of ``result`` (services/swap_report.py),
    # set when the swap is created. Nullable only because the column predates it.
    report_hash: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS_TZ, nullable=False, server_default=func.now())

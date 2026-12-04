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


class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(nullable=False)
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


class Run(Base):
    __tablename__ = "runs"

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

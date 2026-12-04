"""studies + study_runs: a judge study pins a set of baseline runs

Revision ID: 0010_studies
Revises: 0009_run_source_run
Create Date: 2026-12-02

A study is a fixed set of baseline runs, one per (test set, agent), scored by
one judge. Re-judge runs of those baselines and human scores on their outputs
supply the other raters. study_runs.run_id has no ON DELETE action on purpose:
the API refuses to delete a run that a study pins, so a study never silently
loses data.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010_studies"
down_revision: str | None = "0009_run_source_run"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "studies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("question", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("name", name="uq_studies_name"),
    )
    op.create_table(
        "study_runs",
        sa.Column(
            "study_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("studies.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("runs.id"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_study_runs_run_id", "study_runs", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_study_runs_run_id", table_name="study_runs")
    op.drop_table("study_runs")
    op.drop_table("studies")

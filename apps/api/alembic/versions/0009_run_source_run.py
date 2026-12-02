"""runs.source_run_id: a re-judged run points at the run whose outputs it scored

Revision ID: 0009_run_source_run
Revises: 0008_run_config_hash
Create Date: 2026-12-02

A re-judge creates a new run that scores the stored agent outputs of an existing
run with another judge model (or rubric) and never calls the agent. This column
records which run supplied those outputs. ON DELETE SET NULL: deleting the
source keeps the re-judged run's own scores readable.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0009_run_source_run"
down_revision: str | None = "0008_run_config_hash"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runs",
        sa.Column("source_run_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_runs_source_run_id_runs",
        "runs",
        "runs",
        ["source_run_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_runs_source_run_id_runs", "runs", type_="foreignkey")
    op.drop_column("runs", "source_run_id")

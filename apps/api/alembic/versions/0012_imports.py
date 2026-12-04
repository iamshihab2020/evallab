"""Imported outputs: run origin, external agents, test set snapshots

Revision ID: 0012_imports
Revises: 0011_case_results_unique
Create Date: 2026-12-04

Lets a user bring two models' outputs in a file instead of having EvalLab call
the models. The outputs are judged as two runs over one frozen copy of the cases.

- runs.origin: executed, rejudged or imported. Backfilled from source_run_id.
- agents.kind: prompt (callable) or external (a label for a model EvalLab
  cannot call), plus a free-text provider.
- test_set_snapshots and runs.test_set_snapshot_id (nullable for now; only
  imported runs fill it in this revision).
- imported_outputs: the supplied text, kept so a retry can judge it again.

Every new NOT NULL column has a server default, so code that predates this
revision can still insert rows after it is applied.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0012_imports"
down_revision: str | None = "0011_case_results_unique"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "runs",
        sa.Column("origin", sa.String(), nullable=False, server_default="executed"),
    )
    op.execute("UPDATE runs SET origin = 'rejudged' WHERE source_run_id IS NOT NULL")
    op.create_check_constraint(
        "ck_runs_origin", "runs", "origin IN ('executed', 'rejudged', 'imported')"
    )

    op.add_column(
        "agents",
        sa.Column("kind", sa.String(), nullable=False, server_default="prompt"),
    )
    op.add_column("agents", sa.Column("provider", sa.String(), nullable=True))
    op.create_check_constraint("ck_agents_kind", "agents", "kind IN ('prompt', 'external')")

    op.create_table(
        "test_set_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "test_set_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_sets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.String(), nullable=False),
        sa.Column("cases", postgresql.JSONB(), nullable=False),
        sa.Column("domain_context", sa.Text(), nullable=True),
        sa.Column("backfilled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("test_set_id", "content_hash", name="uq_test_set_snapshots_content"),
    )
    op.create_index(
        "ix_test_set_snapshots_test_set_id", "test_set_snapshots", ["test_set_id"]
    )

    op.add_column(
        "runs",
        sa.Column("test_set_snapshot_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_runs_test_set_snapshot_id",
        "runs",
        "test_set_snapshots",
        ["test_set_snapshot_id"],
        ["id"],
    )
    op.create_index("ix_runs_test_set_snapshot_id", "runs", ["test_set_snapshot_id"])

    op.create_table(
        "imported_outputs",
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("runs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "test_case_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("test_cases.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("output", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("imported_outputs")
    op.drop_index("ix_runs_test_set_snapshot_id", table_name="runs")
    op.drop_constraint("fk_runs_test_set_snapshot_id", "runs", type_="foreignkey")
    op.drop_column("runs", "test_set_snapshot_id")
    op.drop_index("ix_test_set_snapshots_test_set_id", table_name="test_set_snapshots")
    op.drop_table("test_set_snapshots")
    op.drop_constraint("ck_agents_kind", "agents", type_="check")
    op.drop_column("agents", "provider")
    op.drop_column("agents", "kind")
    op.drop_constraint("ck_runs_origin", "runs", type_="check")
    op.drop_column("runs", "origin")

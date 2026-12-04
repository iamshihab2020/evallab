"""swaps: a stored decision on whether a candidate model can replace a baseline

Revision ID: 0014_swaps
Revises: 0013_frozen_cases
Create Date: 2026-12-04

One row per decision. ``result`` holds the verdict and every number behind it,
computed once at creation. Both run references have no ON DELETE: the API
refuses to delete or retry a run a swap pins.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0014_swaps"
down_revision: str | None = "0013_frozen_cases"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "swaps",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column(
            "baseline_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("runs.id"),
            nullable=False,
        ),
        sa.Column(
            "candidate_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("runs.id"),
            nullable=False,
        ),
        sa.Column("tolerance_pp", sa.Float(), nullable=False, server_default="5"),
        sa.Column("alpha", sa.Float(), nullable=False, server_default="0.05"),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("report_hash", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("baseline_run_id <> candidate_run_id", name="ck_swaps_two_runs"),
        sa.CheckConstraint(
            "tolerance_pp > 0 AND tolerance_pp <= 100", name="ck_swaps_tolerance_range"
        ),
        sa.CheckConstraint("alpha > 0 AND alpha < 0.5", name="ck_swaps_alpha_range"),
    )
    op.create_index("ix_swaps_baseline_run_id", "swaps", ["baseline_run_id"])
    op.create_index("ix_swaps_candidate_run_id", "swaps", ["candidate_run_id"])


def downgrade() -> None:
    op.drop_index("ix_swaps_candidate_run_id", table_name="swaps")
    op.drop_index("ix_swaps_baseline_run_id", table_name="swaps")
    op.drop_table("swaps")

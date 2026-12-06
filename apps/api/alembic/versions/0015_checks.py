"""checks: deterministic measures of each output, and a test set's output schema

Revision ID: 0015_checks
Revises: 0014_swaps
Create Date: 2026-12-04

``case_results.checks`` holds values measured without a model (length,
markdown, JSON, refusal, tool call, cut-off; services/checks.py). It is a cache:
a missing or out-of-date value is computed again from the stored output on
read, so existing rows need no backfill. ``test_sets.output_schema`` is an
optional JSON schema the outputs are checked against.

Both columns are nullable and additive: the code on ``main`` ignores them.

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0015_checks"
down_revision: str | None = "0014_swaps"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("case_results", sa.Column("checks", postgresql.JSONB(), nullable=True))
    op.add_column("test_sets", sa.Column("output_schema", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("test_sets", "output_schema")
    op.drop_column("case_results", "checks")

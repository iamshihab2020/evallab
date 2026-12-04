"""case_results: one result per (run, test case)

Revision ID: 0011_case_results_unique
Revises: 0010_studies
Create Date: 2026-12-03

Retry fills a run's gaps by checking which cases have no result and then running
them. Two retries at once could both pass that check and store a case twice,
which a run's stats and a study would then count twice. The constraint makes the
second insert fail instead.

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011_case_results_unique"
down_revision: str | None = "0010_studies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_case_results_run_case", "case_results", ["run_id", "test_case_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_case_results_run_case", "case_results", type_="unique")

"""agent endpoint: the address a run's agent was called at, when not Groq

Revision ID: 0016_agent_endpoint
Revises: 0015_checks
Create Date: 2026-12-05

``runs.agent_endpoint`` holds an OpenAI-compatible base URL (scheme, host, port
and path) for a run whose agent was called outside Groq (services/endpoints.py).
Null means Groq, which is every existing row, so there is no backfill. The key
for the address is never stored.

Nullable and additive: the code on ``main`` ignores it.

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016_agent_endpoint"
down_revision: str | None = "0015_checks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("agent_endpoint", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("runs", "agent_endpoint")

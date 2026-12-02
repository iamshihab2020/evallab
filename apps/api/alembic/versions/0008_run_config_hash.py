"""run config hash: one comparable value per run (PRD D3)

Revision ID: 0008_run_config_hash
Revises: 0007_judge_rubrics
Create Date: 2026-08-25

"""

import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_run_config_hash"
down_revision: str | None = "0007_judge_rubrics"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of src/services/manifest.py as of this revision. Deliberately a copy,
# not an import: a migration is a historical record and must keep producing the same
# bytes even after the application's hashing changes. If the definition ever does
# change, a later revision re-hashes — this one is never edited.
_FIELD_ORDER = (
    "provider",
    "model",
    "temperature",
    "max_tokens",
    "agent_version_id",
    "judge_provider",
    "judge_model",
    "judge_rubric_id",
    "test_set_id",
)
_DEFAULT_PROVIDER = "groq"


def _canonical(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _config_hash(values: dict[str, object]) -> str:
    values = dict(values)
    values["temperature"] = float(values["temperature"])  # type: ignore[arg-type]
    values["max_tokens"] = int(values["max_tokens"])  # type: ignore[call-overload]
    payload = "\n".join(f"{name}={_canonical(values[name])}" for name in _FIELD_ORDER)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def upgrade() -> None:
    # Three-step tightening: nullable column, backfill, then NOT NULL. Adding it
    # NOT NULL outright would fail on any existing row.
    op.add_column("runs", sa.Column("config_hash", sa.String(), nullable=True))

    conn = op.get_bind()
    rows = (
        conn.execute(
            sa.text(
                """
            SELECT r.id,
                   r.test_set_id,
                   r.agent_version_id,
                   r.judge_model,
                   r.judge_rubric_id,
                   COALESCE(av.model, a.model)             AS model,
                   COALESCE(av.temperature, a.temperature) AS temperature,
                   COALESCE(av.max_tokens, a.max_tokens)   AS max_tokens
            FROM runs r
            JOIN agents a ON a.id = r.agent_id
            LEFT JOIN agent_versions av ON av.id = r.agent_version_id
            """,
            ),
        )
        .mappings()
        .all()
    )

    # A run whose agent_version_id is NULL predates version pinning (revision 0004),
    # so its exact prompt snapshot is unrecoverable. It is hashed with the agent's
    # *current* settings and an empty agent_version_id. The empty id is the point:
    # no properly-pinned run can ever produce that string, so an unrecoverable run
    # cannot silently match a reproducible one.
    for row in rows:
        digest = _config_hash(
            {
                "provider": _DEFAULT_PROVIDER,
                "model": row["model"],
                "temperature": row["temperature"],
                "max_tokens": row["max_tokens"],
                "agent_version_id": row["agent_version_id"],
                "judge_provider": _DEFAULT_PROVIDER,
                "judge_model": row["judge_model"],
                "judge_rubric_id": row["judge_rubric_id"],
                "test_set_id": row["test_set_id"],
            },
        )
        conn.execute(
            sa.text("UPDATE runs SET config_hash = :h WHERE id = :id"),
            {"h": digest, "id": row["id"]},
        )

    op.alter_column("runs", "config_hash", nullable=False)
    op.create_index("ix_runs_config_hash", "runs", ["config_hash"])


def downgrade() -> None:
    op.drop_index("ix_runs_config_hash", table_name="runs")
    op.drop_column("runs", "config_hash")

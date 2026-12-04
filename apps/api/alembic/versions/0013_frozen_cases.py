"""Frozen cases: every run pins a snapshot, and the config hash covers it

Revision ID: 0013_frozen_cases
Revises: 0012_imports
Create Date: 2026-12-04

Until now a run recorded ``test_set_id`` only. Cases are edited in place, so two
runs with the same config hash could have measured different cases. This
revision:

1. Gives every run without one a snapshot of its test set, built from the cases
   as they are today and marked ``backfilled``: the cases a past run actually saw
   are not recoverable. A test set's runs share one backfilled snapshot.
2. Makes ``runs.test_set_snapshot_id`` NOT NULL.
3. Keeps each run's nine-field hash in a new ``runs.config_hash_v1`` and
   re-hashes ``config_hash`` over ten fields, the tenth being the snapshot id.
   Migration 0008 asks for exactly this: a changed definition gets a later
   re-hash revision, and 0008 itself is never edited.

Downgrade restores the nine-field hashes and removes the backfilled snapshots.

"""

import hashlib
import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013_frozen_cases"
down_revision: str | None = "0012_imports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# --- Frozen copies of the hashing code as of this revision ------------------
# Copies, not imports: a migration is a historical record and must keep
# producing the same bytes after the application's code changes.
# tests/test_manifest.py and tests/test_snapshots.py check that these agree with
# the live code on the day this revision ships.

_FIELDS_V1 = (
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
_FIELDS_V2 = (*_FIELDS_V1, "test_set_snapshot_id")
_DEFAULT_PROVIDER = "groq"
_EXTERNAL_PROVIDER = "external"


def _canonical(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _hash_fields(values: dict[str, object], fields: tuple[str, ...]) -> str:
    values = dict(values)
    values["temperature"] = float(values["temperature"])  # type: ignore[arg-type]
    values["max_tokens"] = int(values["max_tokens"])  # type: ignore[call-overload]
    payload = "\n".join(f"{name}={_canonical(values[name])}" for name in fields)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _config_hash(values: dict[str, object]) -> str:
    """The ten-field hash, as src/services/manifest.py computes it."""
    return _hash_fields(values, _FIELDS_V2)


def _config_hash_v1(values: dict[str, object]) -> str:
    """The nine-field hash of migration 0008, for downgrade."""
    return _hash_fields(values, _FIELDS_V1)


def _content_hash(cases: list[dict[str, object]], domain_context: str | None) -> str:
    """As src/services/snapshots.py:content_hash. Cases in position order."""
    payload = {
        "domain_context": domain_context or "",
        "cases": [
            {
                "input": c["input"],
                "expected_behavior": c["expected_behavior"],
                "category": c.get("category") or "",
            }
            for c in cases
        ],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _provider(kind: str | None, provider: str | None) -> str:
    """As src/services/manifest.py:agent_provider."""
    if kind != "external":
        return _DEFAULT_PROVIDER
    return provider or _EXTERNAL_PROVIDER


_RUN_CONFIG_SQL = """
    SELECT r.id,
           r.test_set_id,
           r.test_set_snapshot_id,
           r.agent_version_id,
           r.judge_model,
           r.judge_rubric_id,
           a.kind,
           a.provider,
           COALESCE(av.model, a.model)             AS model,
           COALESCE(av.temperature, a.temperature) AS temperature,
           COALESCE(av.max_tokens, a.max_tokens)   AS max_tokens
    FROM runs r
    JOIN agents a ON a.id = r.agent_id
    LEFT JOIN agent_versions av ON av.id = r.agent_version_id
"""


def _values(row: sa.RowMapping) -> dict[str, object]:
    provider = _provider(row["kind"], row["provider"])
    return {
        "provider": provider,
        "model": row["model"],
        "temperature": row["temperature"],
        "max_tokens": row["max_tokens"],
        "agent_version_id": row["agent_version_id"],
        "judge_provider": _DEFAULT_PROVIDER,
        "judge_model": row["judge_model"],
        "judge_rubric_id": row["judge_rubric_id"],
        "test_set_id": row["test_set_id"],
        "test_set_snapshot_id": row["test_set_snapshot_id"],
    }


def _backfill_snapshots(conn: sa.Connection) -> None:
    test_sets = (
        conn.execute(
            sa.text(
                """
                SELECT DISTINCT ts.id, ts.domain_context
                FROM test_sets ts
                JOIN runs r ON r.test_set_id = ts.id
                WHERE r.test_set_snapshot_id IS NULL
                """
            )
        )
        .mappings()
        .all()
    )
    for ts in test_sets:
        rows = (
            conn.execute(
                sa.text(
                    """
                    SELECT id, position, input, expected_behavior, category
                    FROM test_cases
                    WHERE test_set_id = :ts
                    ORDER BY position, created_at, id
                    """
                ),
                {"ts": ts["id"]},
            )
            .mappings()
            .all()
        )
        cases = [
            {
                "id": str(r["id"]),
                "position": r["position"],
                "input": r["input"],
                "expected_behavior": r["expected_behavior"],
                "category": r["category"],
            }
            for r in rows
        ]
        digest = _content_hash(cases, ts["domain_context"])
        # An import may already have frozen identical content for this set.
        snapshot_id = conn.execute(
            sa.text(
                "SELECT id FROM test_set_snapshots "
                "WHERE test_set_id = :ts AND content_hash = :h"
            ),
            {"ts": ts["id"], "h": digest},
        ).scalar()
        if snapshot_id is None:
            snapshot_id = uuid.uuid4()
            conn.execute(
                sa.text(
                    """
                    INSERT INTO test_set_snapshots
                        (id, test_set_id, content_hash, cases, domain_context, backfilled)
                    VALUES (:id, :ts, :h, CAST(:cases AS JSONB), :ctx, true)
                    """
                ),
                {
                    "id": snapshot_id,
                    "ts": ts["id"],
                    "h": digest,
                    "cases": json.dumps(cases, ensure_ascii=False),
                    "ctx": ts["domain_context"],
                },
            )
        conn.execute(
            sa.text(
                "UPDATE runs SET test_set_snapshot_id = :s "
                "WHERE test_set_id = :ts AND test_set_snapshot_id IS NULL"
            ),
            {"s": snapshot_id, "ts": ts["id"]},
        )


def upgrade() -> None:
    conn = op.get_bind()
    _backfill_snapshots(conn)
    op.alter_column("runs", "test_set_snapshot_id", nullable=False)

    op.add_column("runs", sa.Column("config_hash_v1", sa.String(), nullable=True))
    conn.execute(sa.text("UPDATE runs SET config_hash_v1 = config_hash"))
    for row in conn.execute(sa.text(_RUN_CONFIG_SQL)).mappings().all():
        conn.execute(
            sa.text("UPDATE runs SET config_hash = :h WHERE id = :id"),
            {"h": _config_hash(_values(row)), "id": row["id"]},
        )


def downgrade() -> None:
    conn = op.get_bind()
    # Runs created after the upgrade have no stored nine-field hash; compute it.
    for row in conn.execute(sa.text(_RUN_CONFIG_SQL)).mappings().all():
        conn.execute(
            sa.text(
                "UPDATE runs SET config_hash = COALESCE(config_hash_v1, :h) WHERE id = :id"
            ),
            {"h": _config_hash_v1(_values(row)), "id": row["id"]},
        )
    op.drop_column("runs", "config_hash_v1")

    op.alter_column("runs", "test_set_snapshot_id", nullable=True)
    conn.execute(
        sa.text(
            """
            UPDATE runs SET test_set_snapshot_id = NULL
            WHERE test_set_snapshot_id IN (
                SELECT id FROM test_set_snapshots WHERE backfilled
            )
            """
        )
    )
    conn.execute(sa.text("DELETE FROM test_set_snapshots WHERE backfilled"))

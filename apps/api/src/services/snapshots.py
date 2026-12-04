"""Frozen copies of a test set's cases.

A run records ``test_set_id``, but cases can be edited in place, so that id alone
does not say what the run measured. A snapshot copies the ordered cases and the
domain context (which the judge prompt also reads) and hashes them. Two runs
that share a snapshot were scored on identical inputs.

The hash covers content only, never row ids, so the same cases hash the same in
any database.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import TestSetSnapshot


class _CaseLike(Protocol):
    id: Any
    input: str
    expected_behavior: str
    category: str | None
    position: int


def snapshot_cases(cases: Sequence[_CaseLike]) -> list[dict[str, Any]]:
    """The stored copy: one dict per case, in position order."""
    ordered = sorted(cases, key=lambda c: c.position)
    return [
        {
            "id": str(c.id),
            "position": c.position,
            "input": c.input,
            "expected_behavior": c.expected_behavior,
            "category": c.category,
        }
        for c in ordered
    ]


def content_hash(cases: Sequence[dict[str, Any]], domain_context: str | None) -> str:
    """sha256 over the cases' contents in order, plus the domain context.

    Canonical JSON (sorted keys, no spaces, unescaped Unicode) so the digest
    does not depend on how the values reached us.
    """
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


async def get_or_create_snapshot(
    db: AsyncSession,
    test_set_id: Any,
    cases: Sequence[_CaseLike],
    domain_context: str | None,
) -> TestSetSnapshot:
    """Return the test set's snapshot for exactly these cases, creating it if new.

    Flushes but does not commit: the caller owns the transaction.
    """
    stored = snapshot_cases(cases)
    digest = content_hash(stored, domain_context)
    existing = await db.scalar(
        select(TestSetSnapshot).where(
            TestSetSnapshot.test_set_id == test_set_id,
            TestSetSnapshot.content_hash == digest,
        )
    )
    if existing is not None:
        return existing
    snapshot = TestSetSnapshot(
        test_set_id=test_set_id,
        content_hash=digest,
        cases=stored,
        domain_context=domain_context,
    )
    db.add(snapshot)
    await db.flush()
    return snapshot

"""Tests for the run manifest / config hash (PRD §D3).

The pinned digest below is the point of this file. `compute_config_hash` walks
the dataclass in declaration order, so renaming a field, reordering two, adding
one, or changing how a value is stringified all change every hash in the
database — and would silently make historical runs look incomparable to new
ones. That is exactly the failure the hash exists to prevent, so it is pinned.
"""

from __future__ import annotations

import ast
import pathlib
from dataclasses import replace
from uuid import UUID

import pytest

from src.services.manifest import (
    HASHED_FIELDS,
    RunConfig,
    build_manifest,
    compute_config_hash,
    config_from_manifest,
    config_payload,
    diff_config,
    short_hash,
)

AGENT_VERSION_ID = UUID("11111111-1111-4111-8111-111111111111")
JUDGE_RUBRIC_ID = UUID("22222222-2222-4222-8222-222222222222")
TEST_SET_ID = UUID("33333333-3333-4333-8333-333333333333")

KNOWN = RunConfig(
    provider="groq",
    model="llama-3.3-70b-versatile",
    temperature=0.7,
    max_tokens=512,
    agent_version_id=AGENT_VERSION_ID,
    judge_provider="groq",
    judge_model="llama-3.3-70b-versatile",
    judge_rubric_id=JUDGE_RUBRIC_ID,
    test_set_id=TEST_SET_ID,
)

# Recomputing this to make a failing test pass defeats the test. If it breaks,
# the question is whether the hash definition *should* have changed — and if it
# should, existing rows need a re-hash migration.
PINNED_HASH = "d4b7f19d8585acd94e4d43354d0ddc9998d512fc25595b21bcb9dedc12d59479"


def test_known_tuple_hashes_to_the_pinned_digest() -> None:
    assert compute_config_hash(KNOWN) == PINNED_HASH


def test_field_order_matches_the_prd() -> None:
    assert HASHED_FIELDS == (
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


def test_identical_configs_hash_identically() -> None:
    twin = replace(KNOWN)
    assert twin is not KNOWN
    assert compute_config_hash(twin) == compute_config_hash(KNOWN)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("provider", "openai"),
        ("model", "llama-3.1-8b-instant"),
        ("temperature", 0.0),
        ("max_tokens", 513),
        ("agent_version_id", UUID("44444444-4444-4444-8444-444444444444")),
        ("judge_provider", "anthropic"),
        ("judge_model", "llama-3.1-8b-instant"),
        ("judge_rubric_id", UUID("55555555-5555-4555-8555-555555555555")),
        ("test_set_id", UUID("66666666-6666-4666-8666-666666666666")),
    ],
)
def test_every_hashed_field_changes_the_hash(field: str, value: object) -> None:
    """No field is decorative — each one alone must move the digest."""
    changed = replace(KNOWN, **{field: value})
    assert compute_config_hash(changed) != compute_config_hash(KNOWN)
    assert diff_config(KNOWN, changed) == [field]


def test_temperature_normalises_across_int_and_float() -> None:
    """A temperature of 1 and 1.0 are the same setting and must hash the same."""
    as_int = replace(KNOWN, temperature=1)
    as_float = replace(KNOWN, temperature=1.0)
    assert compute_config_hash(as_int) == compute_config_hash(as_float)


def test_temperature_precision_is_not_over_rounded() -> None:
    """0.70 and 0.75 must stay distinct — normalisation is not truncation."""
    assert compute_config_hash(replace(KNOWN, temperature=0.75)) != compute_config_hash(KNOWN)


def test_none_ids_cannot_collide_with_real_ones() -> None:
    """A run with no pinned version must never hash equal to a pinned one."""
    unpinned = replace(KNOWN, agent_version_id=None)
    assert compute_config_hash(unpinned) != compute_config_hash(KNOWN)
    assert "agent_version_id=\n" in config_payload(unpinned)


def test_diff_config_reports_multiple_axes_in_hash_order() -> None:
    other = replace(KNOWN, model="llama-3.1-8b-instant", judge_model="other-judge")
    assert diff_config(KNOWN, other) == ["model", "judge_model"]


def test_diff_config_is_empty_for_identical_configs() -> None:
    assert diff_config(KNOWN, replace(KNOWN)) == []


def test_build_manifest_shows_the_stored_hash_not_a_recomputed_one() -> None:
    """The stored digest is the historical record; divergence must stay visible."""
    stored = "0" * 64
    manifest = build_manifest(KNOWN, config_hash=stored, agent_version=3, judge_rubric_version=1)
    assert manifest.config_hash == stored
    assert manifest.config_hash_short == "0" * 12
    assert manifest.agent_version == 3
    assert manifest.judge_rubric_version == 1


def test_build_manifest_falls_back_to_computing_when_no_hash_stored() -> None:
    manifest = build_manifest(KNOWN)
    assert manifest.config_hash == PINNED_HASH
    assert manifest.config_hash_short == short_hash(PINNED_HASH)


def test_manifest_round_trips_back_to_a_config() -> None:
    manifest = build_manifest(KNOWN)
    assert config_from_manifest(manifest) == KNOWN


def test_migration_0008_hashes_identically_to_the_live_implementation() -> None:
    """The frozen copy in revision 0008 must agree with today's code.

    It is allowed to diverge *later* — that is what freezing it is for — but on
    the day it ships the backfill has to produce the same digests that
    `start_run` will produce for new runs, or every pre-existing run looks
    incomparable to every run created after the migration.
    """
    path = (
        pathlib.Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "0008_run_config_hash.py"
    )
    module: dict[str, object] = {}
    exec(compile(ast.parse(path.read_text(encoding="utf-8")), str(path), "exec"), module)

    frozen_hash = module["_config_hash"]
    assert callable(frozen_hash)
    values = {name: getattr(KNOWN, name) for name in HASHED_FIELDS}
    assert frozen_hash(values) == PINNED_HASH

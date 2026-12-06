"""Run manifest — the configuration that produced a run, plus one hash over it.

PRD §D3. Every run records the ten-field tuple below and a sha256 over it, so
"is a score from three weeks ago still comparable to today's?" is one string
comparison instead of ten field comparisons.

**What the hash promises.** Two runs with the same ``config_hash`` were produced
by the same configuration: same provider, model, sampling parameters, prompt
snapshot (via ``agent_version_id``, which is immutable), rubric text (via
``judge_rubric_id``, likewise immutable) and cases (via
``test_set_snapshot_id``, a frozen copy of the cases and domain context).

The tenth field was added by migration 0013, which re-hashed every run and kept
the old nine-field digest in ``runs.config_hash_v1``. Runs that existed before it
point at a *backfilled* snapshot: the cases as they stood on that day, which may
differ from what the run saw if a case had been edited in between.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, fields
from typing import Any, Protocol
from uuid import UUID

from src.schemas import RunManifest
from src.services.endpoints import provider_label

# Groq, unless a run called its agent at a custom endpoint (services/endpoints.py,
# hashed as "custom:<host[:port]>"). The field has been in the hashed tuple from
# day one, so naming another provider re-hashes no existing Groq run.
DEFAULT_PROVIDER = "groq"
# Hashed as the provider of an imported model when the user named none.
EXTERNAL_PROVIDER = "external"


class _AgentLike(Protocol):
    kind: str
    provider: str | None


def agent_provider(agent: _AgentLike | None, endpoint: str | None = None) -> str:
    """The provider to record for a run's agent.

    An agent EvalLab calls is on Groq, or at the run's custom ``endpoint``
    (``runs.agent_endpoint``). An external agent (imported outputs) is wherever
    the user said it was, or plain "external" when they did not say: recording
    "groq" for a model EvalLab never called would be false.
    """
    if endpoint is not None:
        return provider_label(endpoint)
    if agent is None or agent.kind != "external":
        return DEFAULT_PROVIDER
    return agent.provider or EXTERNAL_PROVIDER


@dataclass(frozen=True)
class RunConfig:
    """The ten hashed fields, in the order they are hashed.

    Declaration order *is* the hash order — ``compute_config_hash`` walks
    ``dataclasses.fields``. Reordering or renaming a field changes every hash,
    which is why ``tests/test_manifest.py`` pins the digest of a known tuple.
    """

    provider: str
    model: str
    temperature: float
    max_tokens: int
    agent_version_id: UUID | None
    judge_provider: str
    judge_model: str
    judge_rubric_id: UUID | None
    test_set_id: UUID
    # Declared last so the first nine payload lines are unchanged from the
    # nine-field hash (migration 0008).
    test_set_snapshot_id: UUID | None

    def __post_init__(self) -> None:
        # Coerce to the declared types before anything hashes them. Python does
        # not enforce annotations, and a temperature that arrives as int 1 must
        # not hash differently from the identical setting as float 1.0.
        object.__setattr__(self, "temperature", float(self.temperature))
        object.__setattr__(self, "max_tokens", int(self.max_tokens))


HASHED_FIELDS: tuple[str, ...] = tuple(f.name for f in fields(RunConfig))


def _canonical(value: Any) -> str:
    """One stable text form per value, independent of how it reached us."""
    if value is None:
        return ""
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, float):
        # Fixed precision so repr differences never leak into the digest. Four
        # decimals is well past any provider's sampling granularity.
        return f"{value:.4f}"
    return str(value)


def config_payload(config: RunConfig) -> str:
    """The exact bytes that get hashed. Kept readable so a mismatch is debuggable."""
    return "\n".join(f"{name}={_canonical(getattr(config, name))}" for name in HASHED_FIELDS)


def compute_config_hash(config: RunConfig) -> str:
    """sha256 hex digest of the config tuple. 64 chars, lowercase."""
    return hashlib.sha256(config_payload(config).encode("utf-8")).hexdigest()


def short_hash(config_hash: str) -> str:
    """First 12 hex chars — what the UI and the export show."""
    return config_hash[:12]


def diff_config(a: RunConfig, b: RunConfig) -> list[str]:
    """Names of the hashed fields that differ, in hash order.

    This is what makes the hash actionable rather than decorative: an A/B whose
    arms differ on more than one axis is not measuring one thing (PRD §F3), and
    a comparison can say *which* axis moved instead of only that something did.
    """
    return [name for name in HASHED_FIELDS if getattr(a, name) != getattr(b, name)]


def build_manifest(
    config: RunConfig,
    *,
    config_hash: str | None = None,
    agent_version: int | None = None,
    judge_rubric_version: int | None = None,
    snapshot_content_hash: str | None = None,
    snapshot_backfilled: bool | None = None,
    config_hash_v1: str | None = None,
) -> RunManifest:
    """Render a config as the API/export block.

    ``config_hash`` is the value *stored on the run*. It is passed in rather than
    recomputed because the stored digest is the historical record: it is what the
    run was filed under, and showing a freshly-computed one would quietly paper
    over a divergence instead of preserving it. It falls back to computing only
    for rows that predate the column.
    """
    return RunManifest(
        config_hash=config_hash or compute_config_hash(config),
        config_hash_short=short_hash(config_hash or compute_config_hash(config)),
        provider=config.provider,
        model=config.model,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
        agent_version_id=config.agent_version_id,
        judge_provider=config.judge_provider,
        judge_model=config.judge_model,
        judge_rubric_id=config.judge_rubric_id,
        test_set_id=config.test_set_id,
        test_set_snapshot_id=config.test_set_snapshot_id,
        agent_version=agent_version,
        judge_rubric_version=judge_rubric_version,
        snapshot_content_hash=snapshot_content_hash,
        snapshot_backfilled=snapshot_backfilled,
        config_hash_v1=config_hash_v1,
    )


def config_from_manifest(manifest: RunManifest) -> RunConfig:
    """Recover the hashed tuple from a rendered manifest, for `diff_config`.

    Written out field by field on purpose: a silent `**kwargs` splat would let a
    field added to one side and not the other pass review unnoticed.
    """
    return RunConfig(
        provider=manifest.provider,
        model=manifest.model,
        temperature=manifest.temperature,
        max_tokens=manifest.max_tokens,
        agent_version_id=manifest.agent_version_id,
        judge_provider=manifest.judge_provider,
        judge_model=manifest.judge_model,
        judge_rubric_id=manifest.judge_rubric_id,
        test_set_id=manifest.test_set_id,
        test_set_snapshot_id=manifest.test_set_snapshot_id,
    )

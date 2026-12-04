"""Model retirements: the hand-kept list, and which agents and judges it hits.

The list lives in ``src/data/retirements.json`` (see the README beside it). It
is read once and checked on startup, so a malformed entry stops the API rather
than hiding a retirement.

A model matches an entry on provider and exact model string, because one string
can name different models at different providers. An imported model whose
provider was never given matches on the string alone, and says so. Everything
here is pure apart from reading the file: the route passes rows in.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from src.schemas import (
    RetirementAgentRef,
    RetirementEntry,
    RetirementList,
    RetirementMatch,
    Retirements,
    RunRetirement,
)
from src.services.manifest import DEFAULT_PROVIDER, EXTERNAL_PROVIDER, agent_provider

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "retirements.json"

# The list is stale once its least recently checked entry is older than this.
STALE_AFTER_DAYS = 30

# Custom endpoints that are a listed provider's own API, so a model called there
# is matched as that provider's. Any other host is a provider of its own.
PROVIDER_HOSTS = {"api.openai.com": "openai", "api.groq.com": "groq"}

MatchedOn = Literal["provider", "name"]


def parse(text: str) -> RetirementList:
    """Validate the file's text. Strict: dates must be YYYY-MM-DD strings."""
    return RetirementList.model_validate_json(text, strict=True)


@cache
def shipped() -> RetirementList:
    """The list in the repository, read once."""
    return parse(DATA_FILE.read_text(encoding="utf-8"))


def today_utc() -> date:
    return datetime.now(UTC).date()


def days_left(entry: RetirementEntry, today: date) -> int:
    return (entry.retires_on - today).days


def is_retired(entry: RetirementEntry, today: date) -> bool:
    """From the shutdown date on: a provider turns the model off that day."""
    return days_left(entry, today) <= 0


def provider_key(label: str | None) -> str | None:
    """The list's name for a recorded provider, or None when it is unknown.

    ``label`` is what a run records (``services/manifest.agent_provider``):
    "groq", a provider the user typed for an import ("OpenAI"), "external" when
    they typed none, or ``custom:<host>`` for a custom endpoint.
    """
    if label is None:
        return None
    text = label.strip().casefold()
    if not text or text == EXTERNAL_PROVIDER:
        return None
    if text.startswith("custom:"):
        host = urlsplit("//" + text.removeprefix("custom:")).hostname
        return PROVIDER_HOSTS.get(host or "", text)
    # "Open AI" and "openai" are the same provider.
    return "".join(ch for ch in text if ch.isalnum())


def find(
    entries: Iterable[RetirementEntry], provider: str | None, model: str
) -> tuple[RetirementEntry, MatchedOn] | None:
    """The entry for this model, and whether the provider took part in the match."""
    key = provider_key(provider)
    if key is None:
        same = [e for e in entries if e.model == model]
        if not same:
            return None
        # Two providers listing one string: warn about the sooner date.
        return min(same, key=lambda e: e.retires_on), "name"
    for entry in entries:
        if entry.provider == key and entry.model == model:
            return entry, "provider"
    return None


def retired_on_groq(
    model: str,
    today: date | None = None,
    entries: Iterable[RetirementEntry] | None = None,
) -> RetirementEntry | None:
    """The entry if Groq has shut this model down, so a call to it would 404."""
    found = find(shipped().entries if entries is None else entries, DEFAULT_PROVIDER, model)
    if found is None:
        return None
    entry, _ = found
    return entry if is_retired(entry, today or today_utc()) else None


def format_day(day: date) -> str:
    """16 Aug 2026: the same on every machine, unlike a locale format."""
    return f"{day.day} {day:%b %Y}"


# --- matching rows from the database -----------------------------------------


# Not frozen: manifest.agent_provider takes it through a protocol of plain
# attributes, which a frozen dataclass does not satisfy.
@dataclass
class AgentRow:
    id: UUID
    name: str
    kind: str
    provider: str | None
    model: str


@dataclass(frozen=True)
class RunRow:
    id: UUID
    agent_id: UUID
    status: str
    # The pinned agent version's model; None if that version is gone.
    model: str | None
    judge_model: str
    judge_rubric_id: UUID | None
    snapshot_id: UUID | None
    endpoint: str | None


def _notice_fields(entry: RetirementEntry, today: date) -> dict[str, Any]:
    return {
        **entry.model_dump(),
        "days_left": days_left(entry, today),
        "retired": is_retired(entry, today),
    }


def _agent_ref(
    agent: AgentRow,
    entry: RetirementEntry,
    matched_on: MatchedOn,
    runs: Sequence[RunRow],
    entries: Sequence[RetirementEntry],
    today: date,
) -> RetirementAgentRef:
    # The run a swap starts from must have a judge that can still be called:
    # the candidate's run is scored by the same judge.
    latest = next(
        (
            r
            for r in runs
            if r.agent_id == agent.id
            and r.status == "completed"
            and retired_on_groq(r.judge_model, today, entries) is None
        ),
        None,
    )
    swap = None
    if latest is not None and latest.snapshot_id is not None and entry.replacement:
        swap = next(
            (
                r
                for r in runs
                if r.id != latest.id
                and r.status != "failed"
                and r.model == entry.replacement
                and r.snapshot_id == latest.snapshot_id
                and r.judge_model == latest.judge_model
                and r.judge_rubric_id == latest.judge_rubric_id
            ),
            None,
        )
    return RetirementAgentRef(
        id=agent.id,
        name=agent.name,
        matched_on=matched_on,
        latest_run_id=latest.id if latest else None,
        swap_run_id=swap.id if swap else None,
        swap_run_status=swap.status if swap else None,
    )


def match_all(
    entries: Sequence[RetirementEntry],
    agents: Iterable[AgentRow],
    runs: Sequence[RunRow],
    today: date,
) -> list[RetirementMatch]:
    """Entries that some agent's model or some run's judge falls under.

    ``runs`` must be newest first. A prompt agent is matched as a Groq model,
    unless its newest run called it at a custom endpoint; an external agent as
    whatever provider its import named.
    """
    newest_endpoint: dict[UUID, str | None] = {}
    for run in runs:
        newest_endpoint.setdefault(run.agent_id, run.endpoint)

    hit: dict[tuple[str, str], RetirementEntry] = {}
    users: dict[tuple[str, str], list[RetirementAgentRef]] = {}
    for agent in agents:
        provider = agent_provider(agent, newest_endpoint.get(agent.id))
        found = find(entries, provider, agent.model)
        if found is None:
            continue
        entry, matched_on = found
        key = (entry.provider, entry.model)
        hit[key] = entry
        users.setdefault(key, []).append(_agent_ref(agent, entry, matched_on, runs, entries, today))

    judged: set[tuple[str, str]] = set()
    for judge in {r.judge_model for r in runs}:
        found = find(entries, DEFAULT_PROVIDER, judge)
        if found is not None:
            entry, _ = found
            key = (entry.provider, entry.model)
            hit[key] = entry
            judged.add(key)

    return [
        RetirementMatch(
            **_notice_fields(entry, today),
            agents=sorted(users.get(key, []), key=lambda a: a.name.casefold()),
            used_as_judge=key in judged,
        )
        for key, entry in sorted(hit.items(), key=lambda kv: (kv[1].retires_on, kv[0]))
    ]


def build(
    listing: RetirementList,
    agents: Iterable[AgentRow],
    runs: Sequence[RunRow],
    today: date,
) -> Retirements:
    """The whole answer of ``GET /retirements``."""
    oldest = min((e.checked_on for e in listing.entries), default=None)
    since = (today - oldest).days if oldest is not None else None
    return Retirements(
        today=today,
        oldest_checked_on=oldest,
        days_since_check=since,
        stale=since is not None and since > STALE_AFTER_DAYS,
        entries=list(listing.entries),
        matches=match_all(listing.entries, agents, runs, today),
    )


def for_run(
    entries: Iterable[RetirementEntry],
    *,
    agent_provider_label: str,
    agent_model: str | None,
    judge_model: str,
    today: date,
) -> list[RunRetirement]:
    """A run's agent and judge models, where either is on the list."""
    entries = list(entries)
    found: list[RunRetirement] = []
    sides: list[tuple[Literal["agent", "judge"], str, str | None]] = [
        ("agent", agent_provider_label, agent_model),
        ("judge", DEFAULT_PROVIDER, judge_model),
    ]
    for role, provider, model in sides:
        if model is None:
            continue
        match = find(entries, provider, model)
        if match is not None:
            entry, matched_on = match
            found.append(
                RunRetirement(**_notice_fields(entry, today), role=role, matched_on=matched_on)
            )
    return found

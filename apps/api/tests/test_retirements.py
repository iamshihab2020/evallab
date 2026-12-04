"""The retirement list: the loader, day counts, matching, and the run refusal."""

from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from src import models
from src.config import DEFAULT_MODEL
from src.routes.retirements import list_retirements
from src.routes.runs import start_run
from src.schemas import RetirementEntry, RunStart
from src.services import retirements as ret
from src.services.retirements import AgentRow, RunRow

TODAY = date(2026, 12, 5)
GROQ_PAGE = "https://console.groq.com/docs/deprecations"
OPENAI_PAGE = "https://developers.openai.com/api/docs/deprecations"


def _entry(**fields: Any) -> dict[str, Any]:
    return {
        "provider": "openai",
        "model": "gpt-4o-2024-11-20",
        "retires_on": "2027-01-14",
        "replacement": "gpt-6-luna",
        "source_url": OPENAI_PAGE,
        "checked_on": "2026-12-05",
        **fields,
    }


def _file(*entries: dict[str, Any]) -> str:
    return json.dumps({"entries": list(entries)})


def _e(provider: str, model: str, retires_on: date, replacement: str | None = None) -> Any:
    return RetirementEntry(
        provider=provider,
        model=model,
        retires_on=retires_on,
        replacement=replacement,
        source_url=OPENAI_PAGE,
        checked_on=TODAY,
    )


# --- the loader ---------------------------------------------------------------


def test_a_complete_entry_loads() -> None:
    [entry] = ret.parse(_file(_entry(note="Tier limits apply."))).entries
    assert entry.retires_on == date(2027, 1, 14)
    assert entry.note == "Tier limits apply."


@pytest.mark.parametrize(
    "broken",
    [
        {k: v for k, v in _entry().items() if k != "source_url"},
        {k: v for k, v in _entry().items() if k != "checked_on"},
        # The replacement may be null, but it must be written down.
        {k: v for k, v in _entry().items() if k != "replacement"},
        _entry(retires_on="2027-1-14"),
        _entry(retires_on="14 Jan 2027"),
        _entry(checked_on="2026-12-05T10:00:00"),
        _entry(retires_on=20270114),
        _entry(source_url="http://developers.openai.com/api/docs/deprecations"),
        _entry(source_url=""),
        _entry(provider="OpenAI"),
        _entry(model="gpt 4o"),
        _entry(model=""),
        # A misspelt key would otherwise vanish silently.
        {**_entry(), "retires": "2027-01-14"},
    ],
)
def test_the_loader_rejects_a_bad_entry(broken: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ret.parse(_file(broken))


def test_the_loader_rejects_a_model_listed_twice() -> None:
    with pytest.raises(ValidationError, match="listed twice"):
        ret.parse(_file(_entry(), _entry(retires_on="2027-02-01")))


def test_the_shipped_list_loads_and_spares_the_default_model() -> None:
    listing = ret.shipped()
    assert listing.entries
    assert ret.retired_on_groq(DEFAULT_MODEL) is None
    # Neither model the interface offers is on the list at all.
    entries = listing.entries
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b"):
        assert ret.find(entries, "groq", model) is None
    assert ret.retired_on_groq("llama-3.3-70b-versatile") is not None
    assert all(e.source_url in (GROQ_PAGE, OPENAI_PAGE) for e in entries)
    assert all(e.checked_on <= ret.today_utc() for e in entries)


# --- day counts ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("today", "left", "retired"),
    [
        (date(2026, 8, 15), 1, False),
        (date(2026, 8, 16), 0, True),
        (date(2026, 8, 17), -1, True),
    ],
)
def test_day_counts_around_the_shutdown_date(today: date, left: int, retired: bool) -> None:
    entry = _e("groq", "llama-3.3-70b-versatile", date(2026, 8, 16))
    assert ret.days_left(entry, today) == left
    assert ret.is_retired(entry, today) is retired
    refused = ret.retired_on_groq("llama-3.3-70b-versatile", today, [entry])
    assert (refused is not None) is retired


def test_the_shipped_gpt_4o_snapshot_has_40_days_left_on_5_december() -> None:
    found = ret.find(ret.shipped().entries, "openai", "gpt-4o-2024-11-20")
    assert found is not None
    entry, matched_on = found
    assert matched_on == "provider"
    assert ret.days_left(entry, TODAY) == 40
    assert entry.replacement == "gpt-6-luna"


# --- matching -----------------------------------------------------------------

TWO = [
    _e("groq", "shared-model", date(2027, 3, 1)),
    _e("openai", "shared-model", date(2027, 1, 1)),
]


@pytest.mark.parametrize(
    ("provider", "expected", "matched_on"),
    [
        ("groq", "groq", "provider"),
        ("openai", "openai", "provider"),
        ("Open AI", "openai", "provider"),
        ("custom:api.openai.com", "openai", "provider"),
        # No provider given: the string alone, and the sooner of the two dates.
        (None, "openai", "name"),
        ("external", "openai", "name"),
    ],
)
def test_one_string_under_two_providers_matches_the_right_one(
    provider: str | None, expected: str, matched_on: str
) -> None:
    found = ret.find(TWO, provider, "shared-model")
    assert found is not None
    assert (found[0].provider, found[1]) == (expected, matched_on)


@pytest.mark.parametrize("provider", ["anthropic", "custom:localhost:11434", "custom:[::1]:8000"])
def test_another_provider_does_not_match(provider: str) -> None:
    assert ret.find(TWO, provider, "shared-model") is None


def test_an_openai_retirement_does_not_refuse_a_groq_model_of_the_same_name() -> None:
    assert ret.retired_on_groq("shared-model", date(2027, 2, 1), TWO) is None
    assert ret.retired_on_groq("shared-model", date(2027, 3, 1), TWO) is not None


RUBRIC, SNAPSHOT = uuid4(), uuid4()


def _run(agent_id: UUID, **fields: Any) -> RunRow:
    base: dict[str, Any] = {
        "id": uuid4(),
        "agent_id": agent_id,
        "status": "completed",
        "model": None,
        "judge_model": "openai/gpt-oss-120b",
        "judge_rubric_id": RUBRIC,
        "snapshot_id": SNAPSHOT,
        "endpoint": None,
    }
    return RunRow(**{**base, **fields})


def test_an_imported_agent_gets_its_latest_usable_run_and_a_swap_partner() -> None:
    entries = ret.shipped().entries
    old = AgentRow(uuid4(), "Support on 4o", "external", "openai", "gpt-4o-2024-11-20")
    new = AgentRow(uuid4(), "gpt-6-luna", "prompt", None, "gpt-6-luna")
    judged_by_retired = _run(old.id, model=old.model, judge_model="llama-3.3-70b-versatile")
    usable = _run(old.id, model=old.model)
    replay = _run(new.id, model="gpt-6-luna", endpoint="https://api.openai.com/v1")
    other_cases = _run(new.id, model="gpt-6-luna", snapshot_id=uuid4())
    # Newest first, as the route orders them.
    runs = [other_cases, judged_by_retired, replay, usable]

    matches = ret.match_all(entries, [old, new], runs, TODAY)

    by_model = {m.model: m for m in matches}
    assert set(by_model) == {"gpt-4o-2024-11-20", "llama-3.3-70b-versatile"}
    four_o = by_model["gpt-4o-2024-11-20"]
    assert (four_o.days_left, four_o.retired, four_o.used_as_judge) == (40, False, False)
    [ref] = four_o.agents
    assert ref.id == old.id and ref.matched_on == "provider"
    # The newer run was judged by a retired model, so a swap cannot start there.
    assert ref.latest_run_id == usable.id
    # Same frozen cases, judge and rubric; the run on other cases does not pair.
    assert (ref.swap_run_id, ref.swap_run_status) == (replay.id, "completed")

    llama = by_model["llama-3.3-70b-versatile"]
    assert llama.used_as_judge and llama.agents == [] and llama.retired
    # Soonest first.
    assert [m.model for m in matches] == ["llama-3.3-70b-versatile", "gpt-4o-2024-11-20"]


def test_a_prompt_agent_is_matched_as_groq_unless_its_newest_run_went_elsewhere() -> None:
    entries = ret.shipped().entries
    on_groq = AgentRow(uuid4(), "Old", "prompt", None, "llama-3.1-8b-instant")
    via_openai = AgentRow(uuid4(), "GPT-5", "prompt", None, "gpt-5")
    via_ollama = AgentRow(uuid4(), "Local", "prompt", None, "gpt-5")
    unnamed = AgentRow(uuid4(), "Unnamed", "external", None, "gpt-5")
    elsewhere = AgentRow(uuid4(), "Claude", "external", "anthropic", "gpt-5")
    runs = [
        _run(via_openai.id, model="gpt-5", endpoint="https://api.openai.com/v1"),
        _run(via_ollama.id, model="gpt-5", endpoint="http://localhost:11434/v1"),
    ]
    agents = [on_groq, via_openai, via_ollama, unnamed, elsewhere]

    matches = {m.model: m for m in ret.match_all(entries, agents, runs, TODAY)}

    assert [a.name for a in matches["llama-3.1-8b-instant"].agents] == ["Old"]
    gpt5 = matches["gpt-5"]
    assert {(a.name, a.matched_on) for a in gpt5.agents} == {
        ("GPT-5", "provider"),
        ("Unnamed", "name"),
    }
    assert gpt5.days_left == 6
    # No completed run with a current judge yet: nothing to start a swap from.
    unnamed_ref = next(a for a in gpt5.agents if a.name == "Unnamed")
    assert unnamed_ref.latest_run_id is None and unnamed_ref.swap_run_id is None


def test_a_run_page_lists_its_retired_judge_but_not_a_local_model() -> None:
    notes = ret.for_run(
        ret.shipped().entries,
        agent_provider_label="custom:localhost:11434",
        agent_model="gpt-5",
        judge_model="llama-3.3-70b-versatile",
        today=TODAY,
    )
    assert [(n.role, n.model, n.retired) for n in notes] == [
        ("judge", "llama-3.3-70b-versatile", True)
    ]


# --- staleness and the route --------------------------------------------------


@pytest.mark.parametrize(("age", "stale"), [(30, False), (31, True)])
def test_the_list_is_stale_after_30_days(age: int, stale: bool) -> None:
    checked = (TODAY - timedelta(days=age)).isoformat()
    listing = ret.parse(
        _file(_entry(checked_on=checked), _entry(model="gpt-5", checked_on="2026-12-01"))
    )
    built = ret.build(listing, [], [], TODAY)
    assert built.oldest_checked_on == TODAY - timedelta(days=age)
    assert (built.days_since_check, built.stale) == (age, stale)


class _RowsDb:
    """Answers the route's two selects, agents then runs, with fixed rows."""

    def __init__(self, *results: list[Any]) -> None:
        self.results = list(results)

    async def execute(self, _stmt: Any) -> list[Any]:
        return self.results.pop(0)


async def test_the_route_matches_agents_from_the_database() -> None:
    agent_id = uuid4()
    agents = [
        SimpleNamespace(
            id=agent_id,
            name="Support on 4o",
            kind="external",
            provider="openai",
            model="gpt-4o-2024-11-20",
        )
    ]
    runs = [
        SimpleNamespace(
            id=uuid4(),
            agent_id=agent_id,
            status="completed",
            model="gpt-4o-2024-11-20",
            judge_model="openai/gpt-oss-120b",
            judge_rubric_id=RUBRIC,
            test_set_snapshot_id=SNAPSHOT,
            agent_endpoint=None,
        )
    ]
    result = await list_retirements(_RowsDb(agents, runs))  # type: ignore[arg-type]
    assert result.entries == list(ret.shipped().entries)
    [match] = [m for m in result.matches if m.agents]
    assert match.model == "gpt-4o-2024-11-20"
    assert match.agents[0].latest_run_id == runs[0].id


# --- the run refusal ----------------------------------------------------------


class _StartDb:
    def __init__(self, agent: Any, version: Any) -> None:
        self.agent = agent
        self.version = version

    async def get(self, model: type, _key: Any) -> Any:
        if model is models.TestSet:
            return SimpleNamespace(id=uuid4())
        if model is models.Agent:
            return self.agent
        return None

    async def scalar(self, _stmt: Any) -> Any:
        return self.version

    async def scalars(self, _stmt: Any) -> Any:
        return SimpleNamespace(all=lambda: [SimpleNamespace(id=uuid4(), position=0)])


async def test_a_run_on_a_retired_groq_model_is_still_refused() -> None:
    agent = SimpleNamespace(id=uuid4(), name="Old", kind="prompt")
    version = SimpleNamespace(id=uuid4(), model="llama-3.3-70b-versatile")
    with pytest.raises(HTTPException) as exc:
        await start_run(
            RunStart(test_set_id=uuid4(), agent_id=agent.id),
            BackgroundTasks(),
            _StartDb(agent, version),  # type: ignore[arg-type]
        )
    assert exc.value.status_code == 400
    assert "retired on 16 Aug 2026" in exc.value.detail
    assert "Edit the agent" in exc.value.detail


async def test_a_retired_judge_is_refused() -> None:
    agent = SimpleNamespace(id=uuid4(), name="Current", kind="prompt")
    version = SimpleNamespace(id=uuid4(), model=DEFAULT_MODEL)
    with pytest.raises(HTTPException) as exc:
        await start_run(
            RunStart(test_set_id=uuid4(), agent_id=agent.id, judge_model="llama-3.1-8b-instant"),
            BackgroundTasks(),
            _StartDb(agent, version),  # type: ignore[arg-type]
        )
    assert exc.value.status_code == 400
    assert "judge uses llama-3.1-8b-instant" in exc.value.detail

"""Swap routes: refusals, the stored result and its hash, the planner, export, verify,
pinned runs."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException

from src import models
from src.routes.runs import delete_run, retry_run_cases
from src.routes.swaps import (
    create_swap,
    export_swap,
    get_swap,
    plan_swap,
    swap_judge_trust,
    verify_swap,
)
from src.schemas import SwapCreate
from src.services import swap_report

SNAPSHOT = uuid4()
RUBRIC = uuid4()


def _version(**changes: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "id": uuid4(),
        "model": "gpt-4o",
        "system_prompt": "",
        "temperature": 0.0,
        "max_tokens": 0,
    }
    base.update(changes)
    return SimpleNamespace(**base)


def _run(version: SimpleNamespace | None = None, **changes: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "id": uuid4(),
        "status": "completed",
        "test_set_snapshot_id": SNAPSHOT,
        "judge_model": "judge-x",
        "judge_rubric_id": RUBRIC,
        "test_set_id": uuid4(),
        "origin": "imported",
        "config_hash": "h" * 64,
        "source_run_id": None,
        "agent_id": uuid4(),
        "agent_version_id": version.id if version is not None else None,
        "agent_endpoint": None,
    }
    base.update(changes)
    return SimpleNamespace(**base)


def _result(run_id: UUID, case_id: UUID, score: int | None, error: str | None = None) -> Any:
    return SimpleNamespace(run_id=run_id, test_case_id=case_id, judge_score=score, error=error)


class _SwapDb:
    def __init__(
        self,
        runs: list[Any],
        results: list[Any],
        case_ids: list[UUID],
        *,
        versions: Sequence[Any] = (),
        backfilled: bool = False,
        categories: Sequence[str | None] | None = None,
    ) -> None:
        self.runs = {r.id: r for r in runs}
        self.results = results
        self.versions = {v.id: v for v in versions}
        self.snapshot = SimpleNamespace(
            id=SNAPSHOT,
            content_hash="c" * 64,
            backfilled=backfilled,
            cases=[
                {
                    "id": str(c),
                    "position": i,
                    "input": f"question {i}",
                    "category": "billing" if categories is None else categories[i],
                }
                for i, c in enumerate(case_ids)
            ],
        )
        self.added: list[Any] = []

    async def get(self, model: type, key: Any) -> Any:
        if model is models.Run:
            return self.runs.get(key)
        if model is models.TestSetSnapshot:
            return self.snapshot
        if model is models.JudgeRubric:
            return SimpleNamespace(id=RUBRIC, version=3)
        if model is models.AgentVersion:
            return self.versions.get(key)
        if model is models.Agent:
            return SimpleNamespace(kind="external", provider="openai")
        if model is models.Swap:
            return next((s for s in self.added if s.id == key), None)
        return None

    async def scalars(self, stmt: Any) -> Any:
        entity = stmt.column_descriptions[0]["entity"]
        values = (
            self.results if entity is models.CaseResult else [SimpleNamespace(id=RUBRIC, version=1)]
        )

        class _R:
            def all(self) -> list[Any]:
                return values

        return _R()

    async def execute(self, _stmt: Any) -> Any:
        class _Rows:
            def all(self) -> list[Any]:
                return []

        return _Rows()

    def add(self, obj: Any) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        return None

    async def refresh(self, obj: Any) -> None:
        obj.id = uuid4()
        obj.created_at = datetime.now(UTC)


def _body(a: Any, b: Any, **changes: Any) -> SwapCreate:
    return SwapCreate(
        name="gpt-4o to gpt-5.1", baseline_run_id=a.id, candidate_run_id=b.id, **changes
    )


def _thirty_two(a: Any, b: Any) -> tuple[list[UUID], list[Any]]:
    """30 paired cases (3 to fail, 2 to pass), one errored, one baseline-only."""
    cases = [uuid4() for _ in range(32)]
    results = []
    for i, cid in enumerate(cases):
        if i == 30:  # errored on the candidate side: left out and counted
            results += [_result(a.id, cid, 5), _result(b.id, cid, None, error="boom")]
        elif i == 31:  # only the baseline has it
            results.append(_result(a.id, cid, 5))
        elif i < 3:  # passed on baseline, failed on candidate
            results += [_result(a.id, cid, 4), _result(b.id, cid, 2)]
        elif i < 5:  # the reverse
            results += [_result(a.id, cid, 3), _result(b.id, cid, 5)]
        else:
            results += [_result(a.id, cid, 5), _result(b.id, cid, 4)]
    return cases, results


def _pair() -> tuple[SimpleNamespace, SimpleNamespace, list[SimpleNamespace]]:
    va, vb = _version(model="gpt-4o"), _version(model="gpt-5.1")
    return _run(va), _run(vb), [va, vb]


# --- the planner ----------------------------------------------------------------


async def _plan(db: Any, **changes: Any) -> Any:
    """Call the route as FastAPI would, with its defaults filled in."""
    args: dict[str, Any] = {
        "tolerance_pp": 5.0,
        "alpha": 0.05,
        "agreement": 0.85,
        "cases": None,
        "baseline_run_id": None,
        "candidate_run_id": None,
    }
    args.update(changes)
    return await plan_swap(**args, db=db)


@pytest.mark.asyncio
async def test_plan_with_an_assumed_agreement() -> None:
    plan = await _plan(_SwapDb([], [], []))
    assert plan.agreement_source == "assumed"
    assert plan.cases_needed == 471
    assert plan.cases is None and plan.enough is None
    assert plan.smallest_tolerance_pp is None

    with_cases = await _plan(_SwapDb([], [], []), cases=30)
    assert with_cases.enough is False
    assert with_cases.smallest_tolerance_pp == pytest.approx(19.81, abs=0.01)
    assert (await _plan(_SwapDb([], [], []), cases=500)).enough is True


@pytest.mark.asyncio
async def test_plan_measures_agreement_from_two_runs() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions)

    plan = await _plan(db, agreement=0.5, cases=7, baseline_run_id=a.id, candidate_run_id=b.id)

    # 30 paired cases, 5 flipped: the measured values replace the ones given.
    assert plan.agreement_source == "measured"
    assert plan.agreement == pytest.approx(25 / 30)
    assert plan.cases == 30
    assert plan.cases_needed == 524
    assert plan.agreement_low < plan.agreement < plan.agreement_high
    assert plan.enough is False


@pytest.mark.asyncio
async def test_plan_does_not_measure_runs_on_different_cases() -> None:
    a, b = _run(), _run(test_set_snapshot_id=uuid4())
    plan = await _plan(_SwapDb([a, b], [], []), baseline_run_id=a.id, candidate_run_id=b.id)
    assert plan.agreement_source == "assumed"
    assert plan.agreement == 0.85


@pytest.mark.asyncio
async def test_plan_refuses_one_run_and_a_missing_run() -> None:
    a = _run()
    with pytest.raises(HTTPException) as one:
        await _plan(_SwapDb([a], [], []), baseline_run_id=a.id)
    assert one.value.status_code == 400
    with pytest.raises(HTTPException) as missing:
        await _plan(_SwapDb([a], [], []), baseline_run_id=a.id, candidate_run_id=uuid4())
    assert missing.value.status_code == 404


@pytest.mark.asyncio
async def test_a_stored_swap_says_how_small_a_tolerance_its_cases_could_confirm() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions)
    await create_swap(_body(a, b, tolerance_pp=5), db)  # type: ignore[arg-type]

    planner = db.added[0].result["planner"]
    assert planner["agreement_source"] == "measured"
    assert planner["cases"] == 30
    assert planner["agreement"] == pytest.approx(25 / 30, abs=1e-6)
    assert planner["cases_needed"] == 524
    assert planner["enough"] is False
    # 2.802 * sqrt((5/30) / 30) = 0.2088
    assert planner["smallest_tolerance_pp"] == pytest.approx(20.88, abs=0.01)
    assert planner["smallest_tolerance_low_pp"] < 20.88 < planner["smallest_tolerance_high_pp"]


@pytest.mark.asyncio
async def test_a_swap_with_no_paired_case_has_no_planner() -> None:
    a, b, versions = _pair()
    db = _SwapDb([a, b], [], [], versions=versions)
    await create_swap(_body(a, b), db)  # type: ignore[arg-type]
    assert db.added[0].result["planner"] is None


# --- refusals -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "status", "fragment"),
    [
        ({"status": "running"}, 409, "completed"),
        ({"test_set_snapshot_id": uuid4()}, 400, "different cases"),
        ({"judge_model": "judge-y"}, 400, "different models"),
        ({"judge_rubric_id": uuid4()}, 400, "rubric"),
    ],
)
@pytest.mark.asyncio
async def test_create_refuses_runs_that_cannot_be_paired(
    changes: dict[str, Any], status: int, fragment: str
) -> None:
    a, b = _run(), _run(**changes)
    db = _SwapDb([a, b], [], [])
    with pytest.raises(HTTPException) as exc:
        await create_swap(_body(a, b), db)  # type: ignore[arg-type]
    assert exc.value.status_code == status
    assert fragment in exc.value.detail
    assert db.added == []


@pytest.mark.asyncio
async def test_create_refuses_the_same_run_twice_and_a_missing_run() -> None:
    a = _run()
    with pytest.raises(HTTPException) as same:
        await create_swap(_body(a, a), _SwapDb([a], [], []))  # type: ignore[arg-type]
    assert same.value.status_code == 400
    with pytest.raises(HTTPException) as missing:
        await create_swap(_body(a, _run()), _SwapDb([a], [], []))  # type: ignore[arg-type]
    assert missing.value.status_code == 404


# --- the stored result -----------------------------------------------------------


@pytest.mark.asyncio
async def test_create_stores_the_verdict_and_its_numbers() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions)

    read = await create_swap(_body(a, b, tolerance_pp=5), db)  # type: ignore[arg-type]

    (swap,) = db.added
    assert swap.baseline_run_id == a.id and swap.candidate_run_id == b.id
    stored = swap.result
    assert stored["verdict"] == "not_enough_data"
    assert stored["paired_cases"] == 30
    assert stored["excluded_errored"] == 1
    assert stored["unpaired"] == 1
    assert stored["flips"] == {"to_pass": 2, "to_fail": 3}
    assert stored["difference_pp"] == pytest.approx(-100 / 30)
    assert stored["sign_test"]["reading"] == "inconclusive"
    assert any("only one run" in w for w in stored["warnings"])
    assert read.result.verdict == "not_enough_data"


@pytest.mark.asyncio
async def test_the_result_pins_what_it_was_computed_from() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions)
    await create_swap(_body(a, b, tolerance_pp=4, alpha=0.1), db)  # type: ignore[arg-type]

    pinned = db.added[0].result["pinned"]
    assert pinned["baseline"] == {
        "run_id": str(a.id),
        "config_hash": a.config_hash,
        "origin": "imported",
        "provider": "openai",
        "model": "gpt-4o",
    }
    assert pinned["candidate"]["model"] == "gpt-5.1"
    assert pinned["snapshot_id"] == str(SNAPSHOT)
    assert pinned["snapshot_content_hash"] == "c" * 64
    assert pinned["judge_model"] == "judge-x"
    assert pinned["judge_rubric_version"] == 3
    assert (pinned["tolerance_pp"], pinned["alpha"]) == (4, 0.1)


@pytest.mark.asyncio
async def test_every_case_is_listed_in_snapshot_order_with_its_scores() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], list(reversed(results)), cases, versions=versions)
    await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    rows = db.added[0].result["cases"]
    assert [r["position"] for r in rows] == list(range(32))
    assert rows[0] == {
        "position": 0,
        "case_id": str(cases[0]),
        "baseline_score": 4,
        "candidate_score": 2,
        "outcome": "to_fail",
    }
    assert rows[3]["outcome"] == "to_pass"
    assert rows[30]["outcome"] == "excluded"
    assert rows[31] == {
        "position": 31,
        "case_id": str(cases[31]),
        "baseline_score": 5,
        "candidate_score": None,
        "outcome": "unpaired",
    }


@pytest.mark.asyncio
async def test_the_same_runs_give_the_same_result_twice() -> None:
    a, b, versions = _pair()
    cases = [uuid4() for _ in range(40)]
    results = [_result(a.id, c, 5) for c in cases] + [
        _result(b.id, c, 5 if i % 7 else 2) for i, c in enumerate(cases)
    ]
    first = _SwapDb([a, b], results, cases, versions=versions)
    second = _SwapDb([a, b], list(reversed(results)), cases, versions=versions)
    await create_swap(_body(a, b), first)  # type: ignore[arg-type]
    await create_swap(_body(a, b), second)  # type: ignore[arg-type]
    # Result rows arrive in any order; pairs follow the snapshot, so nothing moves.
    assert first.added[0].result == second.added[0].result
    assert first.added[0].report_hash == second.added[0].report_hash


@pytest.mark.asyncio
async def test_the_report_hash_is_stored_and_covers_the_result() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions)
    read = await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    swap = db.added[0]
    assert swap.report_hash == swap_report.report_hash(swap.result)
    assert len(swap.report_hash) == 64
    assert read.report_hash == swap.report_hash
    # Stored as JSONB and read back, the result still hashes the same.
    assert swap_report.report_hash(json.loads(json.dumps(swap.result))) == swap.report_hash


@pytest.mark.parametrize(
    ("changes", "warning"),
    [
        ({"temperature": 0.7}, "the temperature also differs."),
        ({"system_prompt": "Be brief."}, "the system prompt also differs."),
        (
            {"system_prompt": "Be brief.", "temperature": 0.7, "max_tokens": 64},
            "the system prompt, temperature and max tokens also differ.",
        ),
    ],
)
@pytest.mark.asyncio
async def test_a_setting_besides_the_model_that_differs_is_named(
    changes: dict[str, Any], warning: str
) -> None:
    va, vb = _version(), _version(model="gpt-5.1", **changes)
    a, b = _run(va), _run(vb)
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=[va, vb])
    await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    stored = db.added[0].result
    assert stored["settings_changed"] == list(changes)
    assert any(warning in w for w in stored["warnings"])


@pytest.mark.asyncio
async def test_only_the_model_changing_gives_no_settings_warning() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions)
    await create_swap(_body(a, b), db)  # type: ignore[arg-type]
    stored = db.added[0].result
    assert stored["settings_changed"] == []
    assert not any("Besides the model" in w for w in stored["warnings"])


@pytest.mark.asyncio
async def test_a_backfilled_snapshot_and_a_missing_version_are_warned_about() -> None:
    va = _version()
    a, b = _run(va), _run(None)  # the candidate's agent version was deleted
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=[va], backfilled=True)
    await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    stored = db.added[0].result
    assert stored["pinned"]["snapshot_backfilled"] is True
    assert stored["pinned"]["candidate"]["model"] is None
    assert stored["settings_changed"] is None
    assert any("older than frozen cases" in w for w in stored["warnings"])
    assert any("no longer stored" in w for w in stored["warnings"])


@pytest.mark.asyncio
async def test_one_swap_lists_its_flipped_cases_failures_first() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions)
    created = await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    read = await get_swap(created.id, db)  # type: ignore[arg-type]
    assert [(f.outcome, f.position) for f in read.flip_cases] == [
        ("to_fail", 0),
        ("to_fail", 1),
        ("to_fail", 2),
        ("to_pass", 3),
        ("to_pass", 4),
    ]
    first = read.flip_cases[0]
    assert (first.baseline_score, first.candidate_score) == (4, 2)
    assert first.input == "question 0" and first.category == "billing"


@pytest.mark.asyncio
async def test_a_swap_is_split_by_the_frozen_categories() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    # Positions 0-4 flip (3 to fail, 2 to pass); 5-29 go from 5 to 4, which is
    # no flip; 30 errored and 31 is in the baseline only, so neither is in a slice.
    categories = ["billing"] * 12 + ["Refunds"] * 10 + [None] * 10
    db = _SwapDb([a, b], results, cases, versions=versions, categories=categories)
    # The live cases say something else now; the swap reads the frozen copy only.
    for r in results:
        r.test_case = SimpleNamespace(category="edited later")
    created = await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    slices = created.result.slices
    assert slices is not None
    assert [(s.name, s.paired_cases, s.to_fail, s.to_pass, s.too_small) for s in slices] == [
        ("billing", 12, 3, 2, False),
        ("Refunds", 10, 0, 0, False),
        (None, 8, 0, 0, True),
    ]
    assert slices[0].difference_pp == pytest.approx(-100 / 12)
    assert slices[2].ci_low_pp is None
    assert sum(s.paired_cases for s in slices) == created.result.paired_cases

    read = await get_swap(created.id, db)  # type: ignore[arg-type]
    assert {f.slice for f in read.flip_cases} == {"billing"}


@pytest.mark.asyncio
async def test_a_swap_made_before_slices_still_reads() -> None:
    db, swap, _ = await _created()
    swap.result = {k: v for k, v in swap.result.items() if k != "slices"}
    read = await get_swap(swap.id, db)  # type: ignore[arg-type]
    assert read.result.slices is None
    assert len(read.flip_cases) == 5


# --- export ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_exported_file_hashes_to_the_report_hash() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions)
    created = await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    response = await export_swap(created.id, "json", db)  # type: ignore[arg-type]

    body = bytes(response.body)
    assert hashlib.sha256(body).hexdigest() == created.report_hash
    assert response.headers["x-report-hash"] == created.report_hash
    assert "attachment" in response.headers["content-disposition"]
    assert response.media_type == "application/json"
    assert json.loads(body)["verdict"] == "not_enough_data"


@pytest.mark.asyncio
async def test_export_of_a_missing_swap_is_404() -> None:
    with pytest.raises(HTTPException) as exc:
        await export_swap(uuid4(), "json", _SwapDb([], [], []))  # type: ignore[arg-type]
    assert exc.value.status_code == 404


# --- verify ----------------------------------------------------------------------


async def _created(**db_options: Any) -> tuple[_SwapDb, Any, list[Any]]:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _SwapDb([a, b], results, cases, versions=versions, **db_options)
    await create_swap(_body(a, b), db)  # type: ignore[arg-type]
    return db, db.added[0], results


@pytest.mark.asyncio
async def test_verify_matches_when_nothing_changed() -> None:
    db, swap, _ = await _created()
    v = await verify_swap(swap.id, db)  # type: ignore[arg-type]
    assert v.status == "matches" and v.matches is True
    assert v.recomputed_hash == v.stored_hash == swap.report_hash
    assert v.changed == [] and v.changed_cases == []


@pytest.mark.asyncio
async def test_verify_fails_when_one_stored_score_is_edited() -> None:
    db, swap, results = await _created()
    # A case scored 5 then 4: raising the 4 to 5 keeps it a pass, so the verdict
    # and every count stay the same. Only the score is different.
    edited = next(r for r in results if r.run_id == swap.candidate_run_id and r.judge_score == 4)
    position = next(c["position"] for c in db.snapshot.cases if c["id"] == str(edited.test_case_id))
    edited.judge_score = 5

    v = await verify_swap(swap.id, db)  # type: ignore[arg-type]
    assert v.status == "differs" and v.matches is False
    assert v.recomputed_hash != v.stored_hash
    assert v.changed == ["cases"]
    assert v.changed_cases == [position]


@pytest.mark.asyncio
async def test_verify_fails_when_the_stored_report_is_edited() -> None:
    db, swap, _ = await _created()
    swap.result = {**swap.result, "verdict": "safe"}

    v = await verify_swap(swap.id, db)  # type: ignore[arg-type]
    assert v.status == "differs"
    # The data underneath still gives the stored hash; the document does not.
    assert v.recomputed_hash == v.stored_hash
    assert v.changed == ["verdict"]


@pytest.mark.asyncio
async def test_verify_names_a_report_made_by_older_statistics_code() -> None:
    db, swap, _ = await _created()
    swap.result = {**swap.result, "method": {**swap.result["method"], "version": 0}}

    v = await verify_swap(swap.id, db)  # type: ignore[arg-type]
    assert v.status == "method_changed"
    assert v.matches is False
    assert (v.stored_method_version, v.current_method_version) == (0, 1)


# --- judge trust ------------------------------------------------------------------


class _TrustDb(_SwapDb):
    """Adds re-judge links and human labels, {(run id, case id): score}."""

    def __init__(self, *args: Any, labels: dict[tuple[UUID, UUID], int], **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.labels = labels

    async def scalars(self, stmt: Any) -> Any:
        if stmt.column_descriptions[0]["entity"] is not models.Run:
            return await super().scalars(stmt)
        # The runs sharing the outputs: the root and every re-judge of it.
        root = next(iter(stmt.compile().params.values()))
        ids = [r.id for r in self.runs.values() if root in (r.id, r.source_run_id)]

        class _R:
            def all(self) -> list[Any]:
                return ids

        return _R()

    async def execute(self, stmt: Any) -> Any:
        first = stmt.column_descriptions[0]
        if first["entity"] is not models.CaseResult:
            return await super().execute(stmt)
        allowed = set(next(iter(stmt.compile().params.values())))
        rows = [(run, case, score) for (run, case), score in self.labels.items() if run in allowed]

        class _Rows:
            def all(self) -> list[Any]:
                return rows

        return _Rows()


@pytest.mark.asyncio
async def test_judge_trust_without_labels_withholds_the_verdict() -> None:
    a, b, versions = _pair()
    cases, results = _thirty_two(a, b)
    db = _TrustDb([a, b], results, cases, versions=versions, labels={})
    created = await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    trust = await swap_judge_trust(created.id, db)  # type: ignore[arg-type]
    assert trust.gate == "withheld"
    assert trust.gate_reasons == ["No human labels on this swap's outputs yet."]
    assert (trust.paired_cases, trust.labelled) == (30, 0)
    assert trust.thresholds.min_labels == 30
    # The stored verdict is untouched: withheld is shown, never stored.
    assert created.result.verdict == "not_enough_data"


@pytest.mark.asyncio
async def test_judge_trust_finds_labels_on_the_runs_a_rejudge_shares_outputs_with() -> None:
    a, b, versions = _pair()
    source = _run()
    stranger = _run()
    b.source_run_id = source.id  # the candidate re-judged ``source``'s outputs
    cases, results = _thirty_two(a, b)
    labels = {(a.id, cases[i]): 5 for i in range(10)}
    labels |= {(source.id, cases[i]): 2 for i in range(10, 15)}
    labels[(source.id, cases[5])] = 1
    labels[(b.id, cases[5])] = 5  # the run's own label wins over its source's
    labels[(stranger.id, cases[20])] = 1  # another run's outputs: not used
    labels[(a.id, cases[30])] = 3  # a case left out of the swap: not used
    db = _TrustDb([a, b, source, stranger], results, cases, versions=versions, labels=labels)
    created = await create_swap(_body(a, b), db)  # type: ignore[arg-type]

    trust = await swap_judge_trust(created.id, db)  # type: ignore[arg-type]
    assert (trust.labelled_baseline, trust.labelled_candidate) == (10, 6)
    assert (trust.human_pass, trust.human_fail) == (11, 5)


@pytest.mark.asyncio
async def test_judge_trust_of_a_missing_swap_is_404() -> None:
    with pytest.raises(HTTPException) as exc:
        await swap_judge_trust(uuid4(), _TrustDb([], [], [], labels={}))  # type: ignore[arg-type]
    assert exc.value.status_code == 404


# --- runs a swap pins ------------------------------------------------------------


class _PinnedDb:
    """A run that a swap pins: delete and retry must both refuse."""

    def __init__(self, run: Any) -> None:
        self.run = run

    async def get(self, model: type, _key: Any) -> Any:
        return self.run if model is models.Run else None

    async def scalar(self, stmt: Any) -> Any:
        entity = stmt.column_descriptions[0]["entity"]
        return "gpt-4o to gpt-5.1" if entity is models.Swap else None


@pytest.mark.asyncio
async def test_a_run_a_swap_pins_cannot_be_deleted() -> None:
    with pytest.raises(HTTPException) as exc:
        await delete_run(uuid4(), _PinnedDb(_run()))  # type: ignore[arg-type]
    assert exc.value.status_code == 409
    assert "swap" in exc.value.detail


@pytest.mark.asyncio
async def test_a_run_a_swap_pins_cannot_be_retried() -> None:
    with pytest.raises(HTTPException) as exc:
        await retry_run_cases(uuid4(), BackgroundTasks(), _PinnedDb(_run()))  # type: ignore[arg-type]
    assert exc.value.status_code == 409
    assert "swap" in exc.value.detail

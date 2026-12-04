"""A swap's decision report: what it holds, how it is hashed, how it is checked.

A swap's ``result`` is a pure function of stored data:

- both runs' stored case scores,
- the frozen snapshot of the cases,
- the runs' fixed settings (agent version, judge, rubric),
- ``tolerance_pp`` and ``alpha``,
- the statistics code, named by ``method.version``, the case planner
  (services/planner.py) and the split by category (services/slices.py).

No clock, model call or live test case is read, so the server can rebuild the
result at any time and compare it with the stored one (``verify``).

``report_hash`` is sha256 over the canonical bytes of ``result``: keys sorted,
no spaces, UTF-8, every float rounded to 6 decimals. The JSON export is exactly
those bytes, so ``sha256sum`` of the downloaded file equals the hash on the
page. The swap's name and creation time are outside the hash: they label the
decision, they are not part of it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Agent, AgentVersion, CaseResult, JudgeRubric, Run, TestSetSnapshot
from src.schemas import (
    SwapCase,
    SwapCaseOutcome,
    SwapFlipCase,
    SwapFlips,
    SwapMethod,
    SwapPinned,
    SwapPinnedRun,
    SwapPlan,
    SwapResult,
    SwapSignTest,
    SwapSlice,
    SwapVerification,
)
from src.services import planner, slices
from src.services.manifest import agent_provider
from src.services.stats import PASS_SCORE
from src.services.swap_verdict import METHOD_VERSION, MIN_PAIRED_CASES, decide

DECIMALS = 6
# Above this share of shared cases left out, the verdict carries a warning:
# excluding errors can hide a model that crashes where the other answered.
EXCLUDED_WARNING_SHARE = 0.10
# Agent settings compared between the two sides, besides the model itself.
SETTINGS = ("system_prompt", "temperature", "max_tokens")
_SETTING_LABEL = {
    "system_prompt": "system prompt",
    "temperature": "temperature",
    "max_tokens": "max tokens",
}
_PAIR: dict[SwapCaseOutcome, tuple[bool, bool]] = {
    "both_pass": (True, True),
    "both_fail": (False, False),
    "to_fail": (True, False),
    "to_pass": (False, True),
}
_OUTCOME: dict[tuple[bool, bool], SwapCaseOutcome] = {pair: o for o, pair in _PAIR.items()}
# Outcomes of a case scored on both sides: the cases the verdict counts.
PAIRED_OUTCOMES = frozenset(_PAIR)


# --- canonical form and hash ----------------------------------------------


def normalize(value: Any) -> Any:
    """Every float rounded to DECIMALS places, recursively.

    Rounding makes the stored value and its JSON text agree exactly. Adding 0.0
    turns -0.0 into 0.0, which is all Postgres can store anyway.
    """
    if isinstance(value, bool):  # an int subclass; leave it alone
        return value
    if isinstance(value, float):
        return round(value, DECIMALS) + 0.0
    if isinstance(value, dict):
        return {k: normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v) for v in value]
    return value


def canonical_bytes(result: dict[str, Any]) -> bytes:
    """The exact bytes that are hashed, and that the JSON export sends."""
    text = json.dumps(
        normalize(result),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return text.encode("utf-8")


def report_hash(result: dict[str, Any]) -> str:
    """sha256 hex digest of the canonical bytes. 64 chars, lowercase."""
    return hashlib.sha256(canonical_bytes(result)).hexdigest()


# --- building the result ----------------------------------------------------


def _outcome(base: CaseResult | None, cand: CaseResult | None) -> SwapCaseOutcome:
    if base is None or cand is None:
        return "unpaired"
    if base.error or cand.error or base.judge_score is None or cand.judge_score is None:
        return "excluded"
    return _OUTCOME[(base.judge_score >= PASS_SCORE, cand.judge_score >= PASS_SCORE)]


def case_rows(
    baseline: Iterable[CaseResult],
    candidate: Iterable[CaseResult],
    positions: dict[UUID, int],
) -> list[SwapCase]:
    """One row per case with a result in either run, in snapshot order.

    The order matters: the bootstrap is seeded, so the pairs must reach it in the
    same sequence every time. Cases missing from the snapshot sort last, by id.
    """
    base = {cr.test_case_id: cr for cr in baseline}
    cand = {cr.test_case_id: cr for cr in candidate}
    ids = sorted(set(base) | set(cand), key=lambda c: (positions.get(c, len(positions)), str(c)))
    rows: list[SwapCase] = []
    for case_id in ids:
        b, c = base.get(case_id), cand.get(case_id)
        rows.append(
            SwapCase(
                position=positions.get(case_id),
                case_id=case_id,
                baseline_score=b.judge_score if b is not None else None,
                candidate_score=c.judge_score if c is not None else None,
                outcome=_outcome(b, c),
            )
        )
    return rows


def paired(rows: Iterable[SwapCase]) -> list[tuple[bool, bool]]:
    """(baseline passed, candidate passed) for every case scored on both sides."""
    return [_PAIR[r.outcome] for r in rows if r.outcome in _PAIR]


def slice_rows(
    rows: Iterable[SwapCase], names: dict[str, str | None], *, alpha: float
) -> list[SwapSlice]:
    """The paired cases split by their frozen category."""
    pairs = [(names.get(str(r.case_id)), *_PAIR[r.outcome]) for r in rows if r.outcome in _PAIR]
    return [SwapSlice(**asdict(s)) for s in slices.slices(pairs, alpha=alpha)]


async def load_rows(
    db: AsyncSession, baseline: Run, candidate: Run, positions: dict[UUID, int]
) -> list[SwapCase]:
    """Both runs' stored case results, as case rows in snapshot order."""
    results = (
        await db.scalars(
            select(CaseResult).where(CaseResult.run_id.in_([baseline.id, candidate.id]))
        )
    ).all()
    return case_rows(
        (r for r in results if r.run_id == baseline.id),
        (r for r in results if r.run_id == candidate.id),
        positions,
    )


def plan_schema(plan: planner.CasePlan, source: Literal["assumed", "measured"]) -> SwapPlan:
    """The planner's numbers as served and stored."""
    enough = None if plan.cases is None else plan.cases >= plan.cases_needed
    return SwapPlan(**asdict(plan), agreement_source=source, enough=enough)


def settings_changed(
    baseline: AgentVersion | None, candidate: AgentVersion | None
) -> list[str] | None:
    """Agent settings besides the model that differ; None if one side is gone."""
    if baseline is None or candidate is None:
        return None
    return [name for name in SETTINGS if getattr(baseline, name) != getattr(candidate, name)]


def _warnings(
    rows: Sequence[SwapCase],
    *,
    guard: bool,
    backfilled: bool,
    changed: list[str] | None,
) -> list[str]:
    paired = sum(1 for r in rows if r.outcome in _PAIR)
    excluded = sum(1 for r in rows if r.outcome == "excluded")
    unpaired = sum(1 for r in rows if r.outcome == "unpaired")
    shared = paired + excluded
    out: list[str] = []
    if shared and excluded / shared > EXCLUDED_WARNING_SHARE:
        out.append(
            f"{excluded} of {shared} shared cases errored or were not scored on one side "
            "and were left out. If the candidate errored where the baseline answered, "
            "the verdict is too kind to it."
        )
    if unpaired:
        out.append(f"{unpaired} case(s) have a result in only one run and were left out.")
    if guard:
        out.append(
            "No case went from pass to fail. The lower bound uses the exact limit for "
            "zero failures, because resampling cannot show a drop it never saw."
        )
    if 0 < paired < MIN_PAIRED_CASES:
        out.append(f"Only {paired} paired cases; at least {MIN_PAIRED_CASES} are needed.")
    if backfilled:
        out.append(
            "These runs are older than frozen cases. Their cases were copied later, so a "
            "case edited before the copy may differ from what the models saw."
        )
    if changed is None:
        out.append(
            "One run's agent settings are no longer stored, so it is unknown whether "
            "anything besides the model changed."
        )
    elif changed:
        labels = [_SETTING_LABEL[c] for c in changed]
        names = labels[0] if len(labels) == 1 else f"{', '.join(labels[:-1])} and {labels[-1]}"
        verb = "differs" if len(labels) == 1 else "differ"
        out.append(
            f"Besides the model, the {names} also {verb}. The verdict covers every change "
            "together, not the model alone."
        )
    return out


async def _pinned_run(db: AsyncSession, run: Run) -> tuple[SwapPinnedRun, AgentVersion | None]:
    version = (
        await db.get(AgentVersion, run.agent_version_id)
        if run.agent_version_id is not None
        else None
    )
    agent = await db.get(Agent, run.agent_id)
    pinned = SwapPinnedRun(
        run_id=run.id,
        config_hash=run.config_hash,
        origin=run.origin,
        provider=agent_provider(agent, run.agent_endpoint),
        model=version.model if version is not None else None,
    )
    return pinned, version


async def build_result(
    db: AsyncSession,
    baseline: Run,
    candidate: Run,
    *,
    tolerance_pp: float,
    alpha: float,
) -> dict[str, Any]:
    """The swap's result from stored data, normalized and ready to store or hash.

    The caller has already checked the two runs can be paired (same snapshot,
    judge model and rubric).
    """
    snapshot = await db.get(TestSetSnapshot, baseline.test_set_snapshot_id)
    rubric = await db.get(JudgeRubric, baseline.judge_rubric_id)
    base_pin, base_version = await _pinned_run(db, baseline)
    cand_pin, cand_version = await _pinned_run(db, candidate)

    positions = (
        {UUID(c["id"]): c["position"] for c in snapshot.cases} if snapshot is not None else {}
    )
    names = slices.case_slices(snapshot.cases) if snapshot is not None else {}
    rows = await load_rows(db, baseline, candidate, positions)
    pairs = paired(rows)
    v = decide(pairs, tolerance_pp=tolerance_pp, alpha=alpha)
    plan = planner.plan_from_pairs(pairs, tolerance_pp=tolerance_pp, alpha=alpha)
    changed = settings_changed(base_version, cand_version)
    backfilled = bool(snapshot.backfilled) if snapshot is not None else False

    result = SwapResult(
        verdict=v.verdict,
        reason=v.reason,
        paired_cases=v.paired_cases,
        excluded_errored=sum(1 for r in rows if r.outcome == "excluded"),
        unpaired=sum(1 for r in rows if r.outcome == "unpaired"),
        baseline_pass_rate=v.baseline_pass_rate,
        candidate_pass_rate=v.candidate_pass_rate,
        difference_pp=v.difference_pp,
        ci_low_pp=v.ci_low_pp,
        ci_high_pp=v.ci_high_pp,
        ci_level=v.ci_level,
        method=SwapMethod(
            resamples=v.resamples,
            seed=v.seed,
            zero_count_guard=v.zero_count_guard,
            version=v.method_version,
        ),
        flips=SwapFlips(to_pass=v.flips_to_pass, to_fail=v.flips_to_fail),
        sign_test=SwapSignTest(p_value=v.sign_test_p_value, reading=v.sign_test_reading),
        warnings=_warnings(rows, guard=v.zero_count_guard, backfilled=backfilled, changed=changed),
        pinned=SwapPinned(
            baseline=base_pin,
            candidate=cand_pin,
            snapshot_id=baseline.test_set_snapshot_id,
            snapshot_content_hash=snapshot.content_hash if snapshot is not None else "",
            snapshot_backfilled=backfilled,
            judge_model=baseline.judge_model,
            judge_rubric_version=rubric.version if rubric is not None else None,
            tolerance_pp=tolerance_pp,
            alpha=alpha,
        ),
        settings_changed=changed,
        cases=rows,
        planner=None if plan is None else plan_schema(plan, "measured"),
        slices=slice_rows(rows, names, alpha=alpha),
    )
    normalized: dict[str, Any] = normalize(result.model_dump(mode="json"))
    return normalized


# --- reading and checking a stored report -----------------------------------


def flip_cases(result: dict[str, Any], snapshot: TestSetSnapshot | None) -> list[SwapFlipCase]:
    """Cases that flipped, failures first, each with its frozen input and slice."""
    frozen = {c["id"]: c for c in snapshot.cases} if snapshot is not None else {}
    names = slices.case_slices(snapshot.cases) if snapshot is not None else {}
    out: list[SwapFlipCase] = []
    for outcome in ("to_fail", "to_pass"):
        for row in result.get("cases", []):
            if row["outcome"] != outcome:
                continue
            case = frozen.get(row["case_id"], {})
            out.append(
                SwapFlipCase(
                    position=row["position"],
                    case_id=row["case_id"],
                    outcome=outcome,
                    baseline_score=row["baseline_score"],
                    candidate_score=row["candidate_score"],
                    input=case.get("input"),
                    category=case.get("category"),
                    slice=names.get(row["case_id"]),
                )
            )
    return out


def _changed_cases(stored: list[dict[str, Any]], rebuilt: list[dict[str, Any]]) -> list[int]:
    """Snapshot positions of cases whose stored row differs from the rebuilt one."""
    old = {r["case_id"]: r for r in stored}
    new = {r["case_id"]: r for r in rebuilt}
    positions = {
        (old.get(cid) or new.get(cid) or {}).get("position")
        for cid in set(old) | set(new)
        if old.get(cid) != new.get(cid)
    }
    return sorted(p for p in positions if p is not None)


async def verify(
    db: AsyncSession,
    *,
    stored: dict[str, Any],
    stored_hash: str | None,
    baseline: Run,
    candidate: Run,
    tolerance_pp: float,
    alpha: float,
) -> SwapVerification:
    """Rebuild the result from stored data and compare it with the stored one.

    Three things must agree: the stored hash, the hash of the stored result (the
    document was not edited), and the hash of the rebuilt result (the data under
    it was not edited). A report made by older statistics code cannot match the
    current code bit for bit, so that case is named instead of called a mismatch.
    """
    rebuilt = await build_result(db, baseline, candidate, tolerance_pp=tolerance_pp, alpha=alpha)
    rebuilt_hash = report_hash(rebuilt)
    document = normalize(stored)
    stored_version = int(document.get("method", {}).get("version", 0))

    changed = sorted(k for k in set(document) | set(rebuilt) if document.get(k) != rebuilt.get(k))
    changed_cases = _changed_cases(document.get("cases", []), rebuilt.get("cases", []))

    if stored_version != METHOD_VERSION:
        status = "method_changed"
    elif stored_hash == rebuilt_hash == report_hash(document):
        status = "matches"
    else:
        status = "differs"
    return SwapVerification(
        status=status,
        matches=status == "matches",
        stored_hash=stored_hash,
        recomputed_hash=rebuilt_hash,
        stored_method_version=stored_version,
        current_method_version=METHOD_VERSION,
        changed=changed,
        changed_cases=changed_cases,
    )

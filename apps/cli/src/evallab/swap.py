"""The ``swap`` command's work: upload, wait for the judge, retry gaps, decide.

Every step is an existing API route: ``/health`` until the host is awake,
``POST /imports`` (the app's Import page), ``GET /runs/{id}`` to poll,
``POST /runs/{id}/retry`` for errored cases, ``POST /swaps`` for the verdict
and ``GET /swaps/{id}/judge-trust`` for whether the judge has been checked
against human labels. No statistics are computed here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from evallab.client import Client, EvalLabError
from evallab.files import OutputsFile

FINISHED = {"completed", "failed"}
POLL_SECONDS = 5.0
# Progress lines are for a CI log as much as a terminal: one now and then, not
# one per poll.
PROGRESS_EVERY = 15.0
SIDES = ("baseline", "candidate")


@dataclass(frozen=True)
class SwapRequest:
    name: str
    tolerance_pp: float
    baseline_label: str
    candidate_label: str
    baseline_model: str | None = None
    candidate_model: str | None = None
    baseline_provider: str | None = None
    candidate_provider: str | None = None
    judge_model: str | None = None
    domain_context: str | None = None
    wake_timeout: float = 180.0
    score_timeout: float = 3600.0
    retries: int = 2


@dataclass(frozen=True)
class SwapOutcome:
    swap: dict[str, Any]
    # The judge-trust reading, or why it could not be had.
    trust: dict[str, Any] | None
    trust_error: str | None
    notes: list[str] = field(default_factory=list)


Sleep = Callable[[float], None]
Clock = Callable[[], float]
Say = Callable[[str], None]


def _form(req: SwapRequest) -> dict[str, str]:
    form = {
        "name": req.name,
        "baseline_label": req.baseline_label,
        "candidate_label": req.candidate_label,
    }
    optional = {
        "baseline_model": req.baseline_model,
        "candidate_model": req.candidate_model,
        "baseline_provider": req.baseline_provider,
        "candidate_provider": req.candidate_provider,
        "judge_model": req.judge_model,
        "domain_context": req.domain_context,
    }
    form.update({k: v for k, v in optional.items() if v})
    return form


def _refused(errors: list[dict[str, Any]], shown: int = 10) -> str:
    lines = ["The server refused the file:"]
    lines += [f"  row {e.get('row')}: {e.get('message')}" for e in errors[:shown]]
    if len(errors) > shown:
        lines.append(f"  ... and {len(errors) - shown} more.")
    return "\n".join(lines)


def _has_gaps(run: dict[str, Any]) -> bool:
    return bool(
        run["status"] == "failed"
        or run["errored_cases"] > 0
        or run["completed_cases"] < run["total_cases"]
    )


def _wait(
    client: Client,
    run_ids: list[str],
    deadline: float,
    timeout: float,
    *,
    sleep: Sleep,
    clock: Clock,
    say: Say,
) -> list[dict[str, Any]]:
    """Poll both runs until both are finished, or the deadline passes."""
    said_at: float | None = None
    said_done = -1
    while True:
        runs: list[dict[str, Any]] = [client.get(f"/runs/{rid}") for rid in run_ids]
        done = sum(r["completed_cases"] for r in runs)
        total = sum(r["total_cases"] for r in runs)
        if all(r["status"] in FINISHED for r in runs):
            say(f"Judged {done}/{total} outputs.")
            return runs
        now = clock()
        if done != said_done and (said_at is None or now - said_at >= PROGRESS_EVERY):
            say(f"Judging... {done}/{total} outputs")
            said_at, said_done = now, done
        if now >= deadline:
            minutes = round(timeout / 60)
            raise EvalLabError(
                f"Still judging after {minutes} minute{'' if minutes == 1 else 's'} "
                f"({done}/{total} outputs). "
                f"The runs carry on on the server: {', '.join(run_ids)}."
            )
        sleep(POLL_SECONDS)


def run_swap(
    client: Client,
    req: SwapRequest,
    outputs: OutputsFile,
    *,
    sleep: Sleep,
    clock: Clock,
    say: Say,
) -> SwapOutcome:
    client.wait_until_awake(req.wake_timeout, sleep=sleep, clock=clock, notify=say)

    imported: dict[str, Any] = client.post_form(
        "/imports", data=_form(req), files={"file": (outputs.name, outputs.data)}
    )
    if not imported.get("created"):
        raise EvalLabError(_refused(imported.get("errors") or []))
    run_ids = [str(imported["baseline_run_id"]), str(imported["candidate_run_id"])]
    say(f"Uploaded {imported['cases']} cases. Each output is judged once.")

    deadline = clock() + req.score_timeout
    runs = _wait(client, run_ids, deadline, req.score_timeout, sleep=sleep, clock=clock, say=say)

    # Fill gaps left by a provider blip or a server restart. A retry that is
    # refused (a retired judge, say) ends the retries for that run.
    gave_up: set[str] = set()
    for attempt in range(1, req.retries + 1):
        gaps = [(side, r) for side, r in zip(SIDES, runs, strict=True) if _has_gaps(r)]
        gaps = [(side, r) for side, r in gaps if r["id"] not in gave_up]
        if not gaps:
            break
        for side, r in gaps:
            missing = r["total_cases"] - (r["completed_cases"] - r["errored_cases"])
            say(f"The {side} run has {missing} unscored cases; retrying ({attempt}/{req.retries}).")
            try:
                client.post_json(f"/runs/{r['id']}/retry")
            except EvalLabError as e:
                say(f"The {side} run could not be retried: {e}")
                gave_up.add(r["id"])
        runs = _wait(
            client, run_ids, deadline, req.score_timeout, sleep=sleep, clock=clock, say=say
        )

    notes: list[str] = []
    for side, r in zip(SIDES, runs, strict=True):
        if r["status"] == "failed":
            raise EvalLabError(f"The {side} run scored nothing. {r.get('error') or ''}".strip())
        missing = r["total_cases"] - (r["completed_cases"] - r["errored_cases"])
        if missing > 0:
            notes.append(
                f"{missing} of the {side} run's {r['total_cases']} cases were never scored; "
                "the swap leaves those cases out."
            )

    swap: dict[str, Any] = client.post_json(
        "/swaps",
        {
            "name": req.name,
            "baseline_run_id": run_ids[0],
            "candidate_run_id": run_ids[1],
            "tolerance_pp": req.tolerance_pp,
        },
    )
    try:
        trust: dict[str, Any] | None = client.get(f"/swaps/{swap['id']}/judge-trust")
        trust_error = None
    except EvalLabError as e:
        trust, trust_error = None, str(e)
    return SwapOutcome(swap=swap, trust=trust, trust_error=trust_error, notes=notes)

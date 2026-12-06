"""The verdict as text or JSON, and the exit code a build acts on.

Worded as the swap page words it (``components/swap-verdict.tsx`` and
``components/judge-trust.tsx`` in the web app), so the terminal and the report
never disagree.
"""

from __future__ import annotations

import json
from typing import Any

from evallab.swap import SwapOutcome

SAFE = 0
NOT_SAFE = 1
BAD_ARGUMENTS = 2  # argparse's own code
NOT_ENOUGH_DATA = 3
ERROR = 4
WITHHELD = 5

LABEL = {
    "safe": "Safe to swap",
    "not_safe": "Not safe",
    "not_enough_data": "Not enough data",
}

# The swap verdict's own floor (MIN_PAIRED_CASES in the API's swap_verdict.py).
MIN_PAIRED_CASES = 10


def exit_code(
    verdict: str, gate: str | None, *, not_enough_data_pass: bool, trust_judge: bool
) -> int:
    """``not_enough_data`` has no verdict to withhold, so it is decided first.

    A withheld verdict, or a judge that could not be checked (``gate`` None),
    exits 5 or 4 unless ``trust_judge`` says to act on the judge's scores alone.
    """
    if verdict == "not_enough_data":
        return SAFE if not_enough_data_pass else NOT_ENOUGH_DATA
    if not trust_judge:
        if gate is None:
            return ERROR
        if gate != "open":
            return WITHHELD
    return SAFE if verdict == "safe" else NOT_SAFE


def _change(value: float) -> str:
    """ "7.3 points lower" / "1.0 point higher" / "the same"."""
    rounded = round(abs(value), 1)
    if rounded == 0:
        return "the same"
    unit = "point" if rounded == 1 else "points"
    return f"{rounded:.1f} {unit} {'lower' if value < 0 else 'higher'}"


def _signed(value: float) -> str:
    """ "-3.6", "+4.0", and "0.0" for a bound that rounds to zero."""
    return "0.0" if round(value, 1) == 0 else f"{value:+.1f}"


def verdict_line(result: dict[str, Any], tolerance_pp: float) -> str:
    if result["reason"] == "too_few_cases":
        return (
            f"Not enough data. Only {result['paired_cases']} cases were scored in both runs; "
            f"at least {MIN_PAIRED_CASES} are needed."
        )
    low, high = result.get("ci_low_pp"), result.get("ci_high_pp")
    interval = f" [{_signed(low)}, {_signed(high)}]" if low is not None and high is not None else ""
    return (
        f"{LABEL[result['verdict']]}. The candidate's pass rate is "
        f"{_change(result['difference_pp'])}{interval}; "
        f"your tolerance is a drop of {tolerance_pp:g} points."
    )


def report_link(swap_id: str, web_url: str | None) -> str | None:
    return f"{web_url.rstrip('/')}/swaps/{swap_id}" if web_url else None


def render(outcome: SwapOutcome, *, trust_judge: bool, report_url: str | None) -> list[str]:
    swap = outcome.swap
    result = swap["result"]
    line = verdict_line(result, swap["tolerance_pp"])
    gate = outcome.trust.get("gate") if outcome.trust else None
    lines: list[str] = []

    if result["verdict"] == "not_enough_data":
        lines.append(line)
    elif outcome.trust_error is not None:
        lines.append(line)
        lines.append(f"The judge could not be checked against human labels: {outcome.trust_error}")
        if not trust_judge:
            lines.append("Exiting 4. Pass --trust-judge to act on the judge's scores alone.")
    elif gate != "open":
        reasons = (outcome.trust or {}).get("gate_reasons") or []
        lines.append("Verdict withheld. " + (reasons[0] if reasons else ""))
        lines.append(f"On the judge's scores alone: {line}")
        if trust_judge:
            lines.append("Exiting on the judge's scores alone, as --trust-judge asks.")
        else:
            lines.append(
                "Label outputs on the two runs' Calibrate pages to check the judge, "
                "or pass --trust-judge to act on its scores alone."
            )
    else:
        lines.append(line)
        caution = (outcome.trust or {}).get("caution")
        if caution:
            lines.append(f"Note: {caution}")

    lines += [f"Note: {w}" for w in result.get("warnings") or []]
    lines += [f"Note: {n}" for n in outcome.notes]
    if report_url:
        lines.append(f"Report: {report_url}")
    else:
        lines.append(
            f"Swap {swap['id']}. Set EVALLAB_WEB_URL to the app's address for a link to its report."
        )
    return lines


def as_json(outcome: SwapOutcome, *, code: int, report_url: str | None) -> str:
    trust = outcome.trust or {}
    return json.dumps(
        {
            "exit_code": code,
            "verdict": outcome.swap["result"]["verdict"],
            "judge_gate": trust.get("gate"),
            "judge_gate_reasons": trust.get("gate_reasons", []),
            "judge_trust_error": outcome.trust_error,
            "report_url": report_url,
            "notes": outcome.notes,
            "swap": outcome.swap,
            "judge_trust": outcome.trust,
        },
        indent=2,
    )

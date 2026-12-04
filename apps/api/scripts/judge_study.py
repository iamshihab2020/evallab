"""Run the judge study, then print its results.

Research question: can a small LLM judge stand in for a large one, and does the
choice of judge change which prompt wins?

Design (see docs/judge-study/PROTOCOL.md):
- Both seed agents answer every case of all three seed test sets (54 cases,
  108 outputs), judged by gpt-oss-120b. These six runs are the baselines.
- Every baseline is re-judged by gpt-oss-20b, and again by gpt-oss-120b to
  measure how consistent one judge is with itself.
- A human scores the 108 outputs blind in the calibration view.

The script is a plain HTTP client of the API, so it runs against a local server
or a deployed one. It is idempotent: it reuses runs that already exist and
retries errored cases, so when Groq's daily quota runs out, run it again the
next day and it carries on where it stopped.

    uv run python scripts/judge_study.py run
    uv run python scripts/judge_study.py report > study-results.md
    uv run python scripts/judge_study.py export   # JSON for docs/report/report.typ
    uv run python scripts/judge_study.py run --base-url https://… --api-key …
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

import httpx

STUDY_NAME = "Judge study v1"
QUESTION = (
    "Can a small LLM judge stand in for a large one, and does the choice of judge "
    "change which prompt wins?"
)
AGENT_MODEL = "openai/gpt-oss-120b"
BASELINE_JUDGE = "openai/gpt-oss-120b"
# Re-judging with the baseline's own model measures its consistency with itself.
REJUDGE_MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
# (test set, [agent A, agent B]): the seed data, A being the earlier prompt.
DESIGN = [
    ("SMS Customer Support v1", ["Support Agent v1 — Concise", "Support Agent v2 — With Empathy"]),
    ("Code Review v1", ["Code Reviewer v1 — Pedantic", "Code Reviewer v2 — Pragmatic"]),
    ("Mental Health Companion v1", ["Companion v1 — Cautious", "Companion v2 — Compassionate"]),
]
# The technical report reads its numbers from here (docs/report/report.typ).
EXPORT_PATH = Path(__file__).resolve().parents[3] / "docs" / "report" / "study.json"
# `export` writes the exploratory checks next to it (see `sensitivity`).
SENSITIVITY_NAME = "sensitivity.json"
MAX_RETRIES = 3
POLL_SECONDS = 15
FINISHED = {"completed", "failed"}


class StudyError(Exception):
    """A problem the person running the script has to fix."""


class Api:
    def __init__(self, base_url: str, api_key: str | None) -> None:
        headers = {"X-API-Key": api_key} if api_key else {}
        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/api/v1", headers=headers, timeout=120
        )

    def get(self, path: str) -> Any:
        return self._send("GET", path)

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._send("POST", path, body)

    def patch(self, path: str, body: dict[str, Any]) -> Any:
        return self._send("PATCH", path, body)

    def _send(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        resp = self._client.request(method, path, json=body)
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except ValueError:
                detail = resp.text
            raise StudyError(f"{method} {path} → {resp.status_code}: {detail}")
        return resp.json() if resp.content else None


def log(message: str) -> None:
    print(message, flush=True)


# --- run ---


def run_study(api: Api, name: str, with_repeat: bool) -> None:
    study = _find_study(api, name)
    if study is None:
        baselines = _run_baselines(api)
        run_ids = [r["id"] for r in baselines]
        study = api.post("/studies", {"name": name, "question": QUESTION, "run_ids": run_ids})
        log(f"Created study “{name}” ({study['id']}).")
    else:
        log(f"Study “{name}” exists; finishing its runs.")
        for info in api.get(f"/studies/{study['id']}")["runs"]:
            _finish(api, info["run_id"], f"{info['test_set_name']} · {info['agent_name']}")

    detail = api.get(f"/studies/{study['id']}")
    judges = [m for m in REJUDGE_MODELS if with_repeat or m != BASELINE_JUDGE]
    for info in detail["runs"]:
        label = f"{info['test_set_name']} · {info['agent_name']}"
        if info["status"] != "completed":
            log(f"  skip re-judges of {label}: the baseline is {info['status']}")
            continue
        existing = {rj["judge_model"]: rj for rj in info["rejudges"]}
        for judge in judges:
            if judge in existing:
                run_id = existing[judge]["run_id"]
            else:
                run_id = api.post(f"/runs/{info['run_id']}/rejudge", {"judge_model": judge})["id"]
                log(f"Started re-judge by {judge} of {label}.")
            _finish(api, run_id, f"{label} · re-judged by {judge}")

    _print_progress(api.get(f"/studies/{study['id']}"))


def _run_baselines(api: Api) -> list[dict[str, Any]]:
    test_sets = {t["name"]: t for t in api.get("/test-sets")}
    agents = {a["name"]: a for a in api.get("/agents")}
    missing = [n for n, _ in DESIGN if n not in test_sets] + [
        a for _, pair in DESIGN for a in pair if a not in agents
    ]
    if missing:
        raise StudyError(
            "Seed data not found: " + ", ".join(missing) + ". Load it first (POST /seeds/all)."
        )

    runs = api.get("/runs")
    baselines: list[dict[str, Any]] = []
    for test_set_name, agent_names in DESIGN:
        for agent_name in agent_names:
            agent = _pin_agent_model(api, agents[agent_name])
            label = f"{test_set_name} · {agent_name}"
            test_set_id = test_sets[test_set_name]["id"]
            run = _existing_baseline(runs, test_set_id, agent["id"], agent["current_version"])
            if run is None:
                # agent_version_id left out: the run pins the agent's latest version.
                run = api.post(
                    "/runs",
                    {
                        "test_set_id": test_set_id,
                        "agent_id": agent["id"],
                        "judge_model": BASELINE_JUDGE,
                    },
                )
                log(f"Started baseline {label}.")
            else:
                log(f"Reusing baseline {label} ({run['id'][:8]}).")
            run = _finish(api, run["id"], label)
            if run["status"] != "completed":
                raise StudyError(
                    f"Baseline {label} is {run['status']} after {MAX_RETRIES} retries: "
                    f"{run.get('error') or 'cases still erroring'}. Groq's daily quota may be "
                    "used up; run this again later and it carries on."
                )
            baselines.append(run)
    return baselines


def _pin_agent_model(api: Api, agent: dict[str, Any]) -> dict[str, Any]:
    """Every agent in the study answers with AGENT_MODEL. Changing it adds a version."""
    if agent["model"] == AGENT_MODEL:
        return agent
    log(f"Moving agent {agent['name']} from {agent['model']} to {AGENT_MODEL} (new version).")
    updated: dict[str, Any] = api.patch(f"/agents/{agent['id']}", {"model": AGENT_MODEL})
    return updated


def _existing_baseline(
    runs: list[dict[str, Any]], test_set_id: str, agent_id: str, version: int
) -> dict[str, Any] | None:
    """The latest run that already is this baseline: same agent version and judge."""
    matches = [
        r
        for r in runs
        if r["test_set_id"] == test_set_id
        and r["agent_id"] == agent_id
        and r["agent_version"] == version
        and r["judge_model"] == BASELINE_JUDGE
        and r["source_run_id"] is None
        and r["total_cases"] > 0
    ]
    # Prefer a completed run, then the newest.
    matches.sort(key=lambda r: (r["status"] == "completed", r["started_at"]))
    return matches[-1] if matches else None


def _finish(api: Api, run_id: str, label: str) -> dict[str, Any]:
    """Wait for a run, then retry its errored cases up to MAX_RETRIES times."""
    run = _wait(api, run_id)
    for attempt in range(1, MAX_RETRIES + 1):
        if run["status"] == "completed" and run["errored_cases"] == 0:
            break
        if run["completed_cases"] >= run["total_cases"] and run["errored_cases"] == 0:
            break
        log(f"  {label}: {run['errored_cases']} errored, retrying ({attempt}/{MAX_RETRIES})")
        try:
            api.post(f"/runs/{run_id}/retry")
        except StudyError as e:
            log(f"  {label}: {e}")
            break
        run = _wait(api, run_id)
    scored = run["completed_cases"] - run["errored_cases"]
    log(f"  {label}: {run['status']}, {scored}/{run['total_cases']} scored")
    return run


def _wait(api: Api, run_id: str) -> dict[str, Any]:
    while True:
        run: dict[str, Any] = api.get(f"/runs/{run_id}")
        if run["status"] in FINISHED:
            return run
        time.sleep(POLL_SECONDS)


def _find_study(api: Api, name: str) -> dict[str, Any] | None:
    return next((s for s in api.get("/studies") if s["name"] == name), None)


def _print_progress(detail: dict[str, Any]) -> None:
    log("")
    log(f"Study {detail['name']} ({detail['id']})")
    for info in detail["runs"]:
        rejudges = ", ".join(
            f"{rj['rater']} {rj['status']} {rj['completed_cases'] - rj['errored_cases']}"
            f"/{rj['total_cases']}"
            for rj in info["rejudges"]
        )
        log(
            f"  {info['test_set_name']} · {info['agent_name']}: {info['status']}, "
            f"human {info['human_scored']}/{info['outputs']}; re-judges: {rejudges or 'none'}"
        )
    labelled = sum(i["human_scored"] for i in detail["runs"])
    outputs = sum(i["outputs"] for i in detail["runs"])
    log(f"Human labels: {labelled}/{outputs}. Score the rest blind on each run's Calibrate page.")


# --- report ---


def report(api: Api, name: str) -> str:
    study = _find_study(api, name)
    if study is None:
        raise StudyError(f"No study named “{name}”. Run `judge_study.py run` first.")
    d = api.get(f"/studies/{study['id']}")
    res = d["results"]
    label = {r["key"]: r["label"] for r in res["raters"]}
    agent_names = {i["agent_id"]: i["agent_name"] for i in d["runs"]}
    set_names = {i["test_set_id"]: i["test_set_name"] for i in d["runs"]}

    lines = [f"# {d['name']}", ""]
    if d["question"]:
        lines += [f"_{d['question']}_", ""]
    lines += [f"Outputs: {res['outputs']}", ""]

    lines += _hypotheses(d, label, agent_names, set_names)

    lines += ["## Agreement between raters", ""]
    lines += [
        "| Raters | n | Weighted κ [95% CI] | Exact | Pass/fail agree | Mean diff |",
        "|---|---|---|---|---|---|",
    ]
    for p in res["agreement"]:
        lines.append(
            f"| {label[p['rater_a']]} vs {label[p['rater_b']]} | {p['n']} | "
            f"{_kappa(p)} | {_pct(p['exact_agreement'])} | {_pct(p['pass_agreement'])} | "
            f"{_num(p['mean_difference'], signed=True)} |"
        )

    lines += ["", "## Is one judge closer than the other?", ""]
    lines += [
        "Δκ = κ(first, reference) − κ(second, reference) on the same outputs, paired "
        "bootstrap 95% CI. Inside ±0.10 = equivalent; excluding 0 favours a judge.",
        "",
        "| Judges | Reference | n | Δκ [95% CI] | Reading |",
        "|---|---|---|---|---|",
    ]
    readings = {
        "equivalent": "equivalent (within ±0.10)",
        "a_higher": "first agrees more",
        "b_higher": "second agrees more",
        "unclear": "can't tell",
        None: "–",
    }
    for k in res["kappa_differences"]:
        ci = f" [{k['ci_low']:+.2f}, {k['ci_high']:+.2f}]" if k["ci_low"] is not None else ""
        lines.append(
            f"| {label[k['rater_a']]} vs {label[k['rater_b']]} | {label[k['reference']]} | "
            f"{k['n']} | {_num(k['difference'], signed=True)}{ci} | {readings[k['reading']]} |"
        )

    lines += ["", "## Raters", ""]
    lines += [
        "| Rater | Scored | Mean score | Pass rate | Median latency | Cost per 100 |",
        "|---|---|---|---|---|---|",
    ]
    for r in res["raters"]:
        latency = f"{r['median_latency_ms']:.0f} ms" if r["median_latency_ms"] is not None else "–"
        cost = f"${r['cost_per_100_usd']:.4f}" if r["cost_per_100_usd"] is not None else "–"
        lines.append(
            f"| {r['label']} | {r['scored']} | {_num(r['mean_score'])} | "
            f"{_pct(r['pass_rate'])} | {latency} | {cost} |"
        )

    lines += ["", "## Which prompt wins?", ""]
    lines += ["| Test set | Rater | Cases | Pass rates | Winner | Sign test p |"]
    lines += ["|---|---|---|---|---|---|"]
    for v in res["verdicts"]:
        if len(v["agent_ids"]) < 2:
            continue
        for rv in v["by_rater"]:
            rates = " vs ".join(
                f"{agent_names[a['agent_id']]} {_pct(a['pass_rate'])}" for a in rv["agents"]
            )
            winner = agent_names[rv["winner"]] if rv["winner"] else "tie"
            if rv["paired_cases"] == 0:
                winner = "–"
            lines.append(
                f"| {set_names[v['test_set_id']]} | {label[rv['rater']]} | {rv['paired_cases']} | "
                f"{rates} | {winner} | {_num(rv['p_value'], digits=3)} |"
            )
        agree = {True: "yes", False: "**no**", None: "–"}[v["judges_agree"]]
        lines.append(f"| {set_names[v['test_set_id']]} | _judges agree_ | | | {agree} | |")

    lines += [
        "",
        f"Human scores changed (score or note) after the first save: {d['human_scores_edited']} "
        "(in blind mode the judge's score shows as soon as a score is picked).",
    ]
    return "\n".join(lines) + "\n"


def export(api: Api, name: str, out: Path) -> None:
    """Save the study's full results as JSON, for the technical report."""
    study = _find_study(api, name)
    if study is None:
        raise StudyError(f"No study named “{name}”. Run `judge_study.py run` first.")
    detail = api.get(f"/studies/{study['id']}")
    out.parent.mkdir(parents=True, exist_ok=True)
    _write_json(out, detail)
    _write_json(out.with_name(SENSITIVITY_NAME), sensitivity(api, detail))


def _write_json(path: Path, data: Any) -> None:
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    log(f"Wrote {path}")


def sensitivity(api: Api, detail: dict[str, Any]) -> dict[str, Any]:
    """Exploratory checks, not in the protocol: two ways the outputs or labels may tilt H1.

    1. Changed human scores. The calibration view shows the baseline judge's score
       as soon as a score is picked, so a score changed afterwards may have moved
       toward it, which would favour the large judge. The API keeps only the
       latest save, so the first score is gone; what is left is to compare the
       scores never changed with the rest. A change is any gap between created_at
       and updated_at, the rule `score_changed` in src/routes/studies.py uses.
    2. Cut-off outputs. An agent reply whose completion used the whole max_tokens
       budget stopped there, often mid-sentence (reasoning tokens come out of the
       same budget). Every rater saw the same cut-off text, so agreement is still
       like for like, but a judge may grade a cut-off reply differently from a
       person.
    """
    # Reuse the API's own statistics, so this check can't drift from them.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.routes.studies import score_changed
    from src.services.study import (
        HUMAN,
        PASS_SCORE,
        ScoredOutput,
        kappa_difference,
        pair_agreement,
    )

    large = detail["baseline_judge_model"]
    raters = {r["key"]: r for r in detail["results"]["raters"]}
    small = next(k for k, r in raters.items() if r["kind"] == "judge" and r["model"] != large)

    @dataclass
    class Labelled:
        output: ScoredOutput
        gap: float  # seconds from the first save to the last
        changed: bool
        cut_off: bool

    every: list[Labelled] = []
    noted = 0  # changed scores that carry a note: a note is saved like a score
    pace: list[dict[str, Any]] = []
    cut_offs: list[dict[str, Any]] = []
    for run in detail["runs"]:
        base = api.get(f"/runs/{run['run_id']}")
        cap = (base.get("manifest") or {}).get("max_tokens")
        rejudge_rows = {
            j["rater"]: {
                c["test_case_id"]: c for c in api.get(f"/runs/{j['run_id']}")["case_results"]
            }
            for j in run["rejudges"]
        }
        firsts: list[datetime] = []
        run_cut = 0
        longest = max((c["agent_output_tokens"] or 0 for c in base["case_results"]), default=0)
        # The API orders outputs by case id, and its bootstrap is seeded, so the
        # same order reproduces its intervals exactly.
        for c in sorted(base["case_results"], key=lambda c: c["test_case_id"]):
            # Built the way the API builds a study's outputs (routes/studies.py):
            # any stored output counts, and a human score on a re-judge's copy of
            # the output stands in when the baseline row has none.
            if c["agent_output"] is None:
                continue
            copies = [rows.get(c["test_case_id"]) for rows in rejudge_rows.values()]
            human = c["human_score"] or next(
                (r["human_score"] for r in copies if r is not None and r["human_score"]), None
            )
            if human is None:
                continue
            created, updated = _time(human["created_at"]), _time(human["updated_at"])
            firsts.append(created)
            scores = {large: c["judge_score"], HUMAN: human["score"]}
            for key, rows in rejudge_rows.items():
                row = rows.get(c["test_case_id"])
                scores[key] = row["judge_score"] if row is not None else None
            output = ScoredOutput(run["test_set_id"], run["agent_id"], c["test_case_id"], scores)
            changed = score_changed(created, updated)
            tokens = c["agent_output_tokens"]
            cut_off = cap is not None and tokens is not None and tokens >= cap
            run_cut += cut_off
            every.append(Labelled(output, (updated - created).total_seconds(), changed, cut_off))
            noted += changed and bool((human["note"] or "").strip())
        firsts.sort()
        steps = [(b - a).total_seconds() for a, b in zip(firsts, firsts[1:], strict=False)]
        pace.append(
            {
                "run_id": run["run_id"],
                "scored": len(firsts),
                "minutes": (firsts[-1] - firsts[0]).total_seconds() / 60 if firsts else None,
                "median_seconds_between": median(steps) if steps else None,
            }
        )
        cut_offs.append(
            {
                "run_id": run["run_id"],
                "agent_name": run["agent_name"],
                "max_tokens": cap,
                "longest_output_tokens": longest,
                "outputs": len(firsts),
                "cut_off": run_cut,
            }
        )

    def pass_rate(scores: list[int | None]) -> float | None:
        given = [s for s in scores if s is not None]
        return sum(s >= PASS_SCORE for s in given) / len(given) if given else None

    def subset(items: list[Labelled]) -> dict[str, Any]:
        outputs = [i.output for i in items]
        diff = kappa_difference(outputs, small, large, HUMAN)
        return {
            "n": len(outputs),
            "large_human": asdict(pair_agreement(large, HUMAN, outputs)),
            "small_human": asdict(pair_agreement(small, HUMAN, outputs)),
            # kappa(small, human) - kappa(large, human), the way H1 reads.
            "h1": {k: v for k, v in asdict(diff).items() if k not in ("rater_a", "rater_b")},
            "pass_rates": {
                key: pass_rate([i.output.scores.get(key) for i in items])
                for key in (large, small, HUMAN)
            },
        }

    return {
        "exploratory": True,
        "large": large,
        "small": small,
        "all": subset(every),
        "unchanged": subset([i for i in every if not i.changed]),
        "changed": subset([i for i in every if i.changed]),
        "changed_with_note": noted,
        "changed_within_one_second": sum(i.changed and abs(i.gap) <= 1 for i in every),
        # A negative gap: two saves overlapped and the earlier one committed last.
        "overlapping_saves": sum(i.gap < 0 for i in every),
        "seconds_to_last_save": sorted(i.gap for i in every if i.changed),
        "cut_off": subset([i for i in every if i.cut_off]),
        "not_cut_off": subset([i for i in every if not i.cut_off]),
        "cut_off_by_run": cut_offs,
        "pace": pace,
    }


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _hypotheses(
    d: dict[str, Any],
    label: dict[str, str],
    agent_names: dict[str, str],
    set_names: dict[str, str],
) -> list[str]:
    """H1-H3 as docs/judge-study/PROTOCOL.md states them, in its own order."""
    res = d["results"]
    base = d["baseline_judge_model"]
    judges = [r for r in res["raters"] if r["kind"] == "judge"]
    large = next((r["key"] for r in judges if r["key"] == base), None)
    small = next((r["key"] for r in judges if r["model"] != base), None)
    repeat = next((r["key"] for r in judges if r["model"] == base and r["key"] != base), None)
    human = next((r["key"] for r in res["raters"] if r["kind"] == "human"), None)

    def oriented(first: str, second: str, ref: str) -> str:
        """kappa(first, ref) - kappa(second, ref), whichever order the API used."""
        for k in res["kappa_differences"]:
            if k["reference"] != ref or {k["rater_a"], k["rater_b"]} != {first, second}:
                continue
            same = k["rater_a"] == first
            sign = 1 if same else -1
            if k["difference"] is None:
                return f"not enough outputs yet (n = {k['n']})"
            diff = sign * k["difference"]
            if k["ci_low"] is None:
                return f"{diff:+.2f} (n = {k['n']}, no interval below 10 outputs)"
            low, high = (k["ci_low"], k["ci_high"]) if same else (-k["ci_high"], -k["ci_low"])
            reading = {
                "equivalent": "equivalent (inside ±0.10)",
                "unclear": "can't tell (interval too wide)",
                "a_higher": f"{label[first if same else second]} agrees more",
                "b_higher": f"{label[second if same else first]} agrees more",
            }[k["reading"]]
            return f"{diff:+.2f} [{low:+.2f}, {high:+.2f}], n = {k['n']}: {reading}"
        return "not computed"

    lines = ["## Pre-specified hypotheses", ""]
    if large and small and human:
        lines.append(
            f"- **H1** κ({label[small]}, human) − κ({label[large]}, human): "
            f"{oriented(small, large, human)}"
        )
    if large and small and repeat:
        lines.append(
            f"- **H2** κ({label[small]}, {label[large]}) − κ({label[repeat]}, {label[large]}): "
            f"{oriented(small, repeat, large)}"
        )
    for v in res["verdicts"]:
        if len(v["agent_ids"]) != 2:
            continue
        picks = {}
        for rv in v["by_rater"]:
            if rv["paired_cases"] == 0:
                continue
            picks[rv["rater"]] = agent_names[rv["winner"]] if rv["winner"] else "tie"
        parts = [
            f"{label[k]}: {picks[k]}"
            for k in (large, small, repeat, human)
            if k is not None and k in picks
        ]
        lines.append(f"- **H3** {set_names[v['test_set_id']]}: " + "; ".join(parts))
    return [*lines, ""]


def _kappa(p: dict[str, Any]) -> str:
    if p["weighted_kappa"] is None:
        return "–"
    ci = f" [{p['ci_low']:.2f}, {p['ci_high']:.2f}]" if p["ci_low"] is not None else ""
    return f"{p['weighted_kappa']:.2f}{ci}"


def _pct(value: float | None) -> str:
    return f"{value * 100:.1f}%" if value is not None else "–"


def _num(value: float | None, *, signed: bool = False, digits: int = 2) -> str:
    if value is None:
        return "–"
    return f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("command", choices=["run", "report", "export"])
    parser.add_argument(
        "--base-url", default=os.environ.get("EVALLAB_URL", "http://localhost:8080")
    )
    parser.add_argument("--api-key", default=os.environ.get("EVALLAB_API_KEY"))
    parser.add_argument("--name", default=STUDY_NAME)
    parser.add_argument(
        "--out", type=Path, default=EXPORT_PATH, help="where `export` writes the JSON"
    )
    parser.add_argument(
        "--no-repeat",
        action="store_true",
        help="skip re-judging with the baseline judge (the self-consistency check)",
    )
    args = parser.parse_args()
    api = Api(args.base_url, args.api_key)
    try:
        if args.command == "run":
            run_study(api, args.name, with_repeat=not args.no_repeat)
        elif args.command == "export":
            export(api, args.name, args.out)
        else:
            sys.stdout.write(report(api, args.name))
    except StudyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

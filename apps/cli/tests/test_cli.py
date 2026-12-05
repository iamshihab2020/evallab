"""The ``swap`` command against a fake EvalLab server.

The fake answers the same routes as the API with canned bodies shaped like its
schemas, and a fake clock makes waiting instant.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from evallab.cli import run
from evallab.output import verdict_line

KEY = "owner-key-test-7731"

RESULTS: dict[str, dict[str, Any]] = {
    "safe": {
        "verdict": "safe",
        "reason": "lower_bound_above_tolerance",
        "paired_cases": 12,
        "difference_pp": 1.0,
        "ci_low_pp": -2.1,
        "ci_high_pp": 4.0,
        "warnings": [],
    },
    "not_safe": {
        "verdict": "not_safe",
        "reason": "upper_bound_below_tolerance",
        "paired_cases": 12,
        "difference_pp": -7.3,
        "ci_low_pp": -11.0,
        "ci_high_pp": -3.6,
        "warnings": [],
    },
    "not_enough_data": {
        "verdict": "not_enough_data",
        "reason": "interval_crosses_tolerance",
        "paired_cases": 12,
        "difference_pp": -2.0,
        "ci_low_pp": -9.0,
        "ci_high_pp": 5.0,
        "warnings": [],
    },
}

ROW = {
    "input": "Where is my order 1182?",
    "expected_behavior": "Gives the tracking status and a delivery date.",
    "baseline_output": "Your order shipped Monday and arrives Thursday.",
    "candidate_output": "Order 1182 is in transit. Expected delivery: Thursday.",
}


class Clock:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps = 0

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds
        self.sleeps += 1


class FakeServer:
    def __init__(
        self,
        *,
        verdict: str = "safe",
        gate: str = "open",
        cases: int = 12,
        asleep: int = 0,
        health_status: int = 200,
        key: str | None = None,
        errored: dict[str, int] | None = None,
        heal_on_retry: bool = True,
        fail_run: str | None = None,
        never_finish: bool = False,
        import_errors: list[dict[str, Any]] | None = None,
        trust_status: int = 200,
        warnings: list[str] | None = None,
    ) -> None:
        self.verdict = verdict
        self.gate = gate
        self.cases = cases
        self.asleep = asleep
        self.health_status = health_status
        self.key = key
        self.errored = errored or {}
        self.heal_on_retry = heal_on_retry
        self.fail_run = fail_run
        self.never_finish = never_finish
        self.import_errors = import_errors
        self.trust_status = trust_status
        self.warnings = warnings or []
        self.calls: list[str] = []
        self.headers: list[httpx.Headers] = []
        self.import_body = b""
        self.swap_body: dict[str, Any] | None = None
        self.retries: dict[str, int] = {"baseline": 0, "candidate": 0}
        self.runs: dict[str, dict[str, Any]] = {
            side: {"done": 0, "status": "running", "errored": 0}
            for side in ("baseline", "candidate")
        }

    def _run(self, side: str) -> dict[str, Any]:
        state = self.runs[side]
        if state["status"] == "running" and not self.never_finish:
            state["done"] = min(self.cases, state["done"] + self.cases // 2)
            if state["done"] >= self.cases:
                if side == self.fail_run:
                    state["status"], state["errored"] = "failed", self.cases
                else:
                    state["status"] = "completed"
                    state["errored"] = self.errored.get(side, 0)
        return {
            "id": f"{side}-run",
            "status": state["status"],
            "total_cases": self.cases,
            "completed_cases": state["done"],
            "errored_cases": state["errored"],
            "error": "All 12 cases errored, so nothing was scored."
            if side == self.fail_run
            else None,
        }

    def _retry(self, side: str) -> None:
        self.retries[side] += 1
        state = self.runs[side]
        state["done"] = self.cases - state["errored"]
        state["status"] = "running"
        if self.heal_on_retry:
            self.errored[side] = 0
            if side == self.fail_run:
                self.fail_run = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        self.calls.append(f"{request.method} {path}")
        self.headers.append(request.headers)
        if path == "/health":
            if self.asleep > 0:
                self.asleep -= 1
                raise httpx.ConnectError("connection refused", request=request)
            if self.health_status != 200:
                return httpx.Response(self.health_status, json={"detail": "Not Found"})
            return httpx.Response(200, json={"status": "ok", "auth_required": bool(self.key)})
        if self.key is not None and request.headers.get("x-api-key") != self.key:
            return httpx.Response(
                401, json={"detail": "This action needs the owner key (X-API-Key header)."}
            )
        if request.method == "POST" and path == "/imports":
            self.import_body = request.read()
            if self.import_errors:
                return httpx.Response(200, json={"created": False, "errors": self.import_errors})
            return httpx.Response(
                201,
                json={
                    "created": True,
                    "cases": self.cases,
                    "baseline_run_id": "baseline-run",
                    "candidate_run_id": "candidate-run",
                },
            )
        if path.startswith("/runs/"):
            side = path.split("/")[2].removesuffix("-run")
            if path.endswith("/retry"):
                self._retry(side)
                return httpx.Response(200, json={"id": f"{side}-run"})
            return httpx.Response(200, json=self._run(side))
        if request.method == "POST" and path == "/swaps":
            self.swap_body = json.loads(request.read())
            result = dict(RESULTS[self.verdict], warnings=self.warnings)
            return httpx.Response(
                201,
                json={
                    "id": "swap-1",
                    "name": self.swap_body["name"],
                    "tolerance_pp": self.swap_body["tolerance_pp"],
                    "result": result,
                },
            )
        if path == "/swaps/swap-1/judge-trust":
            if self.trust_status != 200:
                return httpx.Response(self.trust_status, json={"detail": "boom"})
            reasons = (
                []
                if self.gate == "open"
                else ["Only 0 outputs are labelled; at least 30 are needed."]
            )
            return httpx.Response(
                200, json={"gate": self.gate, "gate_reasons": reasons, "caution": None}
            )
        return httpx.Response(404, json={"detail": "Not Found"})


@pytest.fixture
def outputs(tmp_path: Path) -> Path:
    path = tmp_path / "outputs.jsonl"
    path.write_text("\n".join(json.dumps(ROW) for _ in range(12)) + "\n", encoding="utf-8")
    return path


def invoke(
    server: FakeServer, *args: str, env: dict[str, str] | None = None
) -> tuple[int, str, str, Clock]:
    out, err, clock = io.StringIO(), io.StringIO(), Clock()
    code = run(
        list(args),
        env={"EVALLAB_URL": "http://evallab.test", **(env or {})},
        transport=httpx.MockTransport(server.handler),
        sleep=clock.sleep,
        clock=clock.now,
        stdout=out,
        stderr=err,
    )
    return code, out.getvalue(), err.getvalue(), clock


# --- verdicts and exit codes ---


@pytest.mark.parametrize(
    ("verdict", "gate", "flags", "expected"),
    [
        ("safe", "open", [], 0),
        ("not_safe", "open", [], 1),
        ("not_enough_data", "open", [], 3),
        ("not_enough_data", "open", ["--not-enough-data", "pass"], 0),
        ("not_safe", "open", ["--not-enough-data", "pass"], 1),
        ("safe", "withheld", [], 5),
        ("not_safe", "withheld", [], 5),
        ("not_enough_data", "withheld", [], 3),
        ("safe", "withheld", ["--trust-judge"], 0),
        ("not_safe", "withheld", ["--trust-judge"], 1),
    ],
)
def test_exit_code_follows_the_verdict_and_the_judge_gate(
    outputs: Path, verdict: str, gate: str, flags: list[str], expected: int
) -> None:
    server = FakeServer(verdict=verdict, gate=gate)
    code, _, _, _ = invoke(server, "swap", str(outputs), *flags)
    assert code == expected
    assert server.swap_body is not None


def test_not_safe_prints_the_verdict_and_the_report_link(outputs: Path) -> None:
    server = FakeServer(verdict="not_safe")
    code, out, err, _ = invoke(
        server, "swap", str(outputs), env={"EVALLAB_WEB_URL": "https://app.test/"}
    )
    assert code == 1
    assert out.splitlines() == [
        "Not safe. The candidate's pass rate is 7.3 points lower [-11.0, -3.6]; "
        "your tolerance is a drop of 5 points.",
        "Report: https://app.test/swaps/swap-1",
    ]
    assert "Uploaded 12 cases" in err
    assert "Judged 24/24 outputs." in err


def test_without_a_web_address_the_swap_id_is_printed(outputs: Path) -> None:
    _, out, _, _ = invoke(FakeServer(), "swap", str(outputs))
    assert "Swap swap-1. Set EVALLAB_WEB_URL" in out


def test_a_withheld_verdict_says_so_and_why(outputs: Path) -> None:
    code, out, _, _ = invoke(FakeServer(verdict="safe", gate="withheld"), "swap", str(outputs))
    assert code == 5
    lines = out.splitlines()
    assert lines[0] == "Verdict withheld. Only 0 outputs are labelled; at least 30 are needed."
    assert lines[1].startswith("On the judge's scores alone: Safe to swap.")
    assert "--trust-judge" in lines[2]


def test_a_judge_that_cannot_be_checked_is_an_error_unless_trusted(outputs: Path) -> None:
    code, out, _, _ = invoke(FakeServer(trust_status=500), "swap", str(outputs))
    assert code == 4
    assert "could not be checked against human labels" in out
    code, _, _, _ = invoke(FakeServer(trust_status=500), "swap", str(outputs), "--trust-judge")
    assert code == 0


def test_server_warnings_are_passed_on(outputs: Path) -> None:
    server = FakeServer(warnings=["12% of the candidate's cases errored."])
    _, out, _, _ = invoke(server, "swap", str(outputs))
    assert "Note: 12% of the candidate's cases errored." in out


def test_json_prints_only_the_result(outputs: Path) -> None:
    code, out, err, _ = invoke(FakeServer(verdict="not_safe"), "swap", str(outputs), "--json")
    body = json.loads(out)
    assert body["exit_code"] == code == 1
    assert body["verdict"] == "not_safe"
    assert body["judge_gate"] == "open"
    assert body["swap"]["id"] == "swap-1"
    assert "Judged" in err


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (-7.3, "7.3 points lower"),
        (1.0, "1.0 point higher"),
        (0.04, "the same"),
    ],
)
def test_verdict_line_words_the_change(value: float, expected: str) -> None:
    result = dict(RESULTS["safe"], difference_pp=value)
    assert f"pass rate is {expected} [" in verdict_line(result, 5)


def test_a_bound_of_zero_has_no_sign() -> None:
    result = dict(RESULTS["safe"], difference_pp=0.0, ci_low_pp=-26.5, ci_high_pp=-0.01)
    assert "[-26.5, 0.0]" in verdict_line(result, 30)


def test_verdict_line_for_too_few_cases() -> None:
    result = dict(RESULTS["not_enough_data"], reason="too_few_cases", paired_cases=4)
    assert verdict_line(result, 5) == (
        "Not enough data. Only 4 cases were scored in both runs; at least 10 are needed."
    )


# --- the request ---


def test_labels_default_to_the_models_and_name_the_swap(outputs: Path) -> None:
    server = FakeServer()
    invoke(
        server,
        "swap",
        str(outputs),
        "--baseline-model",
        "gpt-4o-2024-11-20",
        "--baseline-provider",
        "openai",
        "--candidate-model",
        "gpt-4.1",
        "--tolerance",
        "3",
    )
    body = server.import_body.decode()
    assert 'name="baseline_label"\r\n\r\ngpt-4o-2024-11-20' in body
    assert 'name="candidate_label"\r\n\r\ngpt-4.1' in body
    assert 'name="baseline_provider"\r\n\r\nopenai' in body
    assert 'name="candidate_provider"' not in body
    assert 'filename="outputs.jsonl"' in body
    assert server.swap_body == {
        "name": "outputs: gpt-4o-2024-11-20 vs gpt-4.1",
        "baseline_run_id": "baseline-run",
        "candidate_run_id": "candidate-run",
        "tolerance_pp": 3.0,
    }


@pytest.mark.parametrize(
    "args",
    [
        ["swap"],
        ["swap", "x.jsonl", "--tolerance", "0"],
        ["swap", "x.jsonl", "--tolerance", "abc"],
        ["swap", "x.jsonl", "--not-enough-data", "maybe"],
        ["swap", "x.jsonl", "--api-key", KEY],
    ],
)
def test_bad_arguments_exit_2(args: list[str]) -> None:
    server = FakeServer()
    code, _, _, _ = invoke(server, *args)
    assert code == 2
    assert server.calls == []


# --- waking the server ---


def test_a_sleeping_server_is_waited_for(outputs: Path) -> None:
    code, _, err, clock = invoke(FakeServer(asleep=3), "swap", str(outputs))
    assert code == 0
    assert err.count("Waiting for the server to wake up") == 1
    assert clock.t >= 15


def test_a_server_that_never_answers_is_an_error(outputs: Path) -> None:
    server = FakeServer(asleep=10**6)
    code, _, err, clock = invoke(server, "swap", str(outputs), "--wake-timeout", "60")
    assert code == 4
    assert "did not answer within 60 seconds" in err
    assert "POST /imports" not in server.calls
    assert 60 <= clock.t < 70


def test_a_wrong_address_fails_at_once(outputs: Path) -> None:
    server = FakeServer(health_status=404)
    code, _, err, clock = invoke(server, "swap", str(outputs))
    assert code == 4
    assert "Is it an EvalLab API address?" in err
    assert clock.sleeps == 0


# --- judging, retries and gaps ---


def test_errored_cases_are_retried(outputs: Path) -> None:
    server = FakeServer(errored={"candidate": 3})
    code, _, err, _ = invoke(server, "swap", str(outputs))
    assert code == 0
    assert server.retries == {"baseline": 0, "candidate": 1}
    assert "The candidate run has 3 unscored cases; retrying (1/2)." in err


def test_a_run_that_scores_nothing_is_an_error(outputs: Path) -> None:
    server = FakeServer(fail_run="baseline", heal_on_retry=False)
    code, _, err, _ = invoke(server, "swap", str(outputs))
    assert code == 4
    assert server.retries["baseline"] == 2
    assert "The baseline run scored nothing. All 12 cases errored" in err
    assert server.swap_body is None


def test_cases_still_errored_after_retries_are_noted(outputs: Path) -> None:
    server = FakeServer(errored={"baseline": 2}, heal_on_retry=False)
    code, out, _, _ = invoke(server, "swap", str(outputs))
    assert code == 0
    assert server.retries["baseline"] == 2
    assert "Note: 2 of the baseline run's 12 cases were never scored" in out


def test_judging_that_never_ends_times_out(outputs: Path) -> None:
    server = FakeServer(never_finish=True)
    code, _, err, _ = invoke(server, "swap", str(outputs), "--timeout", "1")
    assert code == 4
    assert "Still judging after 1 minute (" in err
    assert "baseline-run, candidate-run" in err


# --- the file ---


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "the file is empty"),
        (b"  \n\n", "the file is empty"),
        (json.dumps(ROW).encode() + b"\n{not json\n", "line 2: not valid JSON"),
        (b'["a list"]\n', "line 1: each line must be a JSON object"),
        (b"\xff\xfe\x00bad", "not valid UTF-8"),
    ],
)
def test_a_bad_file_is_caught_before_the_server_is_called(
    tmp_path: Path, content: bytes, message: str
) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_bytes(content)
    server = FakeServer()
    code, _, err, _ = invoke(server, "swap", str(path))
    assert code == 4
    assert message in err
    assert server.calls == []


def test_a_missing_file_is_an_error(tmp_path: Path) -> None:
    server = FakeServer()
    code, _, err, _ = invoke(server, "swap", str(tmp_path / "nope.jsonl"))
    assert code == 4
    assert "no such file" in err
    assert server.calls == []


def test_a_file_over_the_limit_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "big.csv"
    path.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    code, _, err, _ = invoke(FakeServer(), "swap", str(path))
    assert code == 4
    assert "the server takes up to 2 MB" in err


def test_rows_the_server_refuses_are_listed(outputs: Path) -> None:
    errors = [{"row": i, "message": "`candidate_output` is empty"} for i in range(1, 14)]
    server = FakeServer(import_errors=errors)
    code, _, err, _ = invoke(server, "swap", str(outputs))
    assert code == 4
    assert "row 3: `candidate_output` is empty" in err
    assert "... and 3 more." in err
    assert server.swap_body is None


# --- the key ---


def test_the_key_is_sent_and_never_printed(outputs: Path) -> None:
    server = FakeServer(key=KEY)
    code, out, err, _ = invoke(server, "swap", str(outputs), env={"EVALLAB_API_KEY": KEY})
    assert code == 0
    assert all(h.get("x-api-key") == KEY for h in server.headers)
    assert KEY not in out + err


def test_a_refused_key_names_the_variable_not_the_value(outputs: Path) -> None:
    server = FakeServer(key="the-right-key")
    code, out, err, _ = invoke(server, "swap", str(outputs), env={"EVALLAB_API_KEY": KEY})
    assert code == 4
    assert "The server refused the key in EVALLAB_API_KEY." in err
    assert KEY not in out + err


def test_a_missing_key_says_which_variable_to_set(outputs: Path) -> None:
    code, _, err, _ = invoke(FakeServer(key=KEY), "swap", str(outputs))
    assert code == 4
    assert "Set EVALLAB_API_KEY." in err

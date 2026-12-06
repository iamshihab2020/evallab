"""``evallab``: the command line.

The server's address comes from ``--url`` or ``EVALLAB_URL``. The owner key
comes only from ``EVALLAB_API_KEY``: a ``--api-key`` flag would put it in shell
history and CI logs.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TextIO

import httpx

from evallab import __version__
from evallab.client import KEY_VARIABLE, Client, EvalLabError
from evallab.files import read_outputs
from evallab.output import (
    BAD_ARGUMENTS,
    ERROR,
    as_json,
    exit_code,
    render,
    report_link,
)
from evallab.swap import SwapRequest, run_swap

DEFAULT_URL = "http://localhost:8080"

EXIT_CODES = """\
exit codes:
  0  safe to swap
  1  not safe
  2  bad arguments
  3  not enough data (0 with --not-enough-data pass)
  4  server, network or file error, or the judge could not be checked
  5  verdict withheld: the judge has not been checked against human labels
     (exits 0 or 1 by the judge's scores with --trust-judge)

environment:
  EVALLAB_URL      the API's address (default http://localhost:8080)
  EVALLAB_API_KEY  the owner key, if the server has one
  EVALLAB_WEB_URL  the app's address, to print a link to the report
"""


def _tolerance(text: str) -> float:
    try:
        value = float(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from e
    if not 0 < value <= 100:
        raise argparse.ArgumentTypeError("must be more than 0 and at most 100 points")
    return value


def _positive(text: str) -> float:
    try:
        value = float(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from e
    if value <= 0:
        raise argparse.ArgumentTypeError("must be more than 0")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evallab", description="Command-line client for an EvalLab server."
    )
    parser.add_argument("--version", action="version", version=f"evallab {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    swap = commands.add_parser(
        "swap",
        help="decide whether a candidate model can replace a baseline",
        description=(
            "Upload both models' outputs, wait for the judge, and print whether the "
            "candidate can replace the baseline. The verdict is the server's."
        ),
        epilog=EXIT_CODES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    swap.add_argument(
        "file",
        type=Path,
        help=(
            "JSONL or CSV, one case per row: input, expected_behavior, baseline_output, "
            "candidate_output and an optional category (the app's Import format)"
        ),
    )
    swap.add_argument(
        "--tolerance",
        type=_tolerance,
        default=5.0,
        help="the largest drop in pass rate you accept, in points (default 5)",
    )
    swap.add_argument("--name", help="name for the test set and the swap")
    for side in ("baseline", "candidate"):
        swap.add_argument(f"--{side}-label", help=f"what to call the {side} (default: its model)")
        swap.add_argument(f"--{side}-model", help=f"the {side}'s model id, e.g. gpt-4o-2024-11-20")
        swap.add_argument(f"--{side}-provider", help=f"who serves the {side}, e.g. openai")
    swap.add_argument("--judge-model", help="the Groq model that judges (default: the server's)")
    swap.add_argument("--domain-context", help="what the judge should know about the domain")
    swap.add_argument(
        "--not-enough-data",
        choices=("fail", "pass"),
        default="fail",
        help="what 'not enough data' does to the exit code (default fail: 3)",
    )
    swap.add_argument(
        "--trust-judge",
        action="store_true",
        help="act on the judge's scores even if no human has checked them",
    )
    swap.add_argument("--json", action="store_true", help="print only the result, as JSON")
    swap.add_argument("--url", help="the API's address (default: EVALLAB_URL)")
    swap.add_argument("--web-url", help="the app's address (default: EVALLAB_WEB_URL)")
    swap.add_argument(
        "--wake-timeout",
        type=_positive,
        default=180.0,
        help="seconds to wait for a sleeping server (default 180)",
    )
    swap.add_argument(
        "--timeout",
        type=_positive,
        default=60.0,
        help="minutes to wait for the judge (default 60)",
    )
    return parser


def _request(args: argparse.Namespace) -> SwapRequest:
    baseline = args.baseline_label or args.baseline_model or "baseline"
    candidate = args.candidate_label or args.candidate_model or "candidate"
    return SwapRequest(
        name=args.name or f"{args.file.stem}: {baseline} vs {candidate}",
        tolerance_pp=args.tolerance,
        baseline_label=baseline,
        candidate_label=candidate,
        baseline_model=args.baseline_model,
        candidate_model=args.candidate_model,
        baseline_provider=args.baseline_provider,
        candidate_provider=args.candidate_provider,
        judge_model=args.judge_model,
        domain_context=args.domain_context,
        wake_timeout=args.wake_timeout,
        score_timeout=args.timeout * 60,
    )


def run(
    argv: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    env = os.environ if env is None else env
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:
        # --help and --version exit 0; a bad argument exits 2.
        return e.code if isinstance(e.code, int) else BAD_ARGUMENTS

    def say(message: str) -> None:
        print(message, file=err, flush=True)

    url = args.url or env.get("EVALLAB_URL") or DEFAULT_URL
    web_url = args.web_url or env.get("EVALLAB_WEB_URL")
    try:
        outputs = read_outputs(args.file)
        say(f"Server: {url}")
        with Client(url, env.get(KEY_VARIABLE) or None, transport=transport) as client:
            outcome = run_swap(client, _request(args), outputs, sleep=sleep, clock=clock, say=say)
    except EvalLabError as e:
        say(f"error: {e}")
        return ERROR
    except KeyboardInterrupt:
        say("Stopped. Anything already uploaded carries on on the server.")
        return 130

    gate = outcome.trust.get("gate") if outcome.trust else None
    code = exit_code(
        outcome.swap["result"]["verdict"],
        gate,
        not_enough_data_pass=args.not_enough_data == "pass",
        trust_judge=args.trust_judge,
    )
    report_url = report_link(str(outcome.swap["id"]), web_url)
    if args.json:
        print(as_json(outcome, code=code, report_url=report_url), file=out)
    else:
        for line in render(outcome, trust_judge=args.trust_judge, report_url=report_url):
            print(line, file=out)
    return code


def main() -> None:
    # A server message may hold characters a Windows console cannot show;
    # replace them rather than crash after the verdict is in.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
    sys.exit(run(sys.argv[1:]))

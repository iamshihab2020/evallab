# evallab (command line)

One command answers "can the candidate model replace the baseline?" against an EvalLab server, and exits with a code a script or a build can act on.

```
$ evallab swap outputs.jsonl --baseline-model gpt-4o-2024-11-20 --candidate-model gpt-4.1 --tolerance 5
Server: https://evallab-api.example.com
Uploaded 60 cases. Each output is judged once.
Judging... 48/120 outputs
Judged 120/120 outputs.
Not safe. The candidate's pass rate is 7.3 points lower [-11.0, -3.6]; your tolerance is a drop of 5 points.
Report: https://evallab.example.com/swaps/<id>
$ echo $?
1
```

It is a thin client. It uploads the file through the same route as the app's Import page, waits for the server's judge, retries cases that errored, and asks the server for the swap verdict. All the statistics are the server's, so the terminal and the report page always agree.

## Install

From a clone of this repository:

```
uv run --directory apps/cli evallab swap path/to/outputs.jsonl
```

Or without a clone, once this directory is on the default branch:

```
uvx --from "git+https://github.com/iamshihab2020/evallab#subdirectory=apps/cli" evallab swap outputs.jsonl
```

Its only dependency is `httpx`. Python 3.11 or newer.

## The file

The app's Import format: JSONL or CSV, one case per row, up to 300 rows and 2 MB.

```
{"input": "Where is my order 1182?", "expected_behavior": "Gives the tracking status and a delivery date.", "category": "orders", "baseline_output": "Your order shipped Monday and arrives Thursday.", "candidate_output": "Order 1182 is in transit. Expected delivery: Thursday."}
```

`category` is optional. The tool checks that the file exists, is UTF-8 and, for JSONL, that every line is a JSON object; the server checks the rest and lists any bad rows.

## Settings

| Variable | What it is |
|---|---|
| `EVALLAB_URL` | The API's address. Default `http://localhost:8080` |
| `EVALLAB_API_KEY` | The owner key, if the server has one. There is no flag for it: flags end up in shell history and CI logs |
| `EVALLAB_WEB_URL` | The app's address, so the tool can print a link to the report |

`evallab swap --help` lists every option. The ones you will use most:

- `--tolerance 5`: the largest drop in pass rate you accept, in percentage points.
- `--baseline-model`, `--candidate-model` (and `--...-provider`): recorded on the runs, so the app's retirement watch knows them. They also name the two sides unless `--baseline-label` and `--candidate-label` do.
- `--json`: print only the result, as JSON. Progress always goes to stderr.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Safe to swap |
| 1 | Not safe |
| 2 | Bad arguments |
| 3 | Not enough data. `--not-enough-data pass` makes it 0 |
| 4 | Server, network or file error, or the judge could not be checked |
| 5 | Verdict withheld: no human has checked the judge on these outputs |

**Why 5 is the usual answer.** The swap page withholds the verdict until at least 30 of the swap's outputs carry a human label and the judge agrees with them (Stage 7, the judge trust panel). A file that was just uploaded has no labels, so its verdict is withheld. Two ways on:

- Label outputs on the two runs' Calibrate pages in the app, then make the swap again from those runs there.
- Pass `--trust-judge` to act on the judge's scores alone. The output still says the verdict was withheld.

## Cost and time

Every output is judged once by the server's Groq key, which is capped at 28 calls a minute and about 1,000 a day on the free tier. A 30-row file is 60 calls, about 2 minutes. A 300-row file is 600 calls: over 21 minutes, and most of a day's quota.

## Privacy

The file goes to whichever server `EVALLAB_URL` names, and is stored there as a test set and two runs. Send production outputs only to a server you control.

## Development

```
cd apps/cli
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy src
```

The tests run against a fake server (`httpx.MockTransport`), so they need neither the API nor Groq.

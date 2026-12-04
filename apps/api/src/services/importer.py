"""Parse and validate an import file: one case per row, with both models' outputs.

Pure functions, no database and no HTTP. The route turns ``ImportFileError``
into a 400 and a non-empty ``errors`` list into an all-or-nothing refusal, the
same contract as the CSV case upload.

Two formats, the same fields:

- JSONL: one JSON object per line. Blank lines are skipped. Row numbers in
  errors are line numbers.
- CSV: a header row, then one case per record. Row numbers count the header as
  row 1, as a spreadsheet does.

Fields: ``input``, ``expected_behavior`` (or ``label``), ``baseline_output``,
``candidate_output``, and optional ``category``. Unknown fields are ignored.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Literal

# 2 MB keeps the whole file comfortably in memory on a free-tier host.
MAX_FILE_BYTES = 2 * 1024 * 1024
# N rows cost 2N judge calls. 300 rows is 600 calls, under Groq's free 1,000
# requests a day with room for retries (CLAUDE.md, services/llm.py).
MAX_ROWS = 300
# Groq also caps tokens per minute; one very long output can stall a run.
MAX_FIELD_CHARS = 8_000

TEXT_FIELDS = ("input", "expected_behavior", "baseline_output", "candidate_output")
# Accepted as another name for expected_behavior: a classification task's
# expected answer is a label (scoring by exact label match comes later).
ALIASES = {"label": "expected_behavior"}

Format = Literal["jsonl", "csv"]


class ImportFileError(ValueError):
    """The file as a whole cannot be read: wrong size, encoding, header or shape."""


@dataclass(frozen=True)
class ImportRow:
    row: int
    input: str
    expected_behavior: str
    category: str | None
    baseline_output: str
    candidate_output: str


@dataclass(frozen=True)
class RowError:
    row: int
    message: str


@dataclass(frozen=True)
class ParsedImport:
    format: Format
    rows: list[ImportRow]
    errors: list[RowError]


def detect_format(filename: str | None, text: str) -> Format:
    """By extension first; otherwise a file whose first character is ``{`` is JSONL."""
    name = (filename or "").lower()
    if name.endswith((".jsonl", ".ndjson")):
        return "jsonl"
    if name.endswith(".csv"):
        return "csv"
    return "jsonl" if text.lstrip().startswith("{") else "csv"


def decode(data: bytes) -> str:
    """Strict UTF-8, with or without a byte-order mark.

    Not ``errors="replace"``: a replaced character inside an output would change
    the text that is about to be judged, silently.
    """
    if len(data) > MAX_FILE_BYTES:
        raise ImportFileError(
            f"The file is {len(data) / 1_048_576:.1f} MB; the limit is "
            f"{MAX_FILE_BYTES // 1_048_576} MB."
        )
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ImportFileError(
            f"The file is not valid UTF-8 (first bad byte at position {e.start}). "
            "Save it as UTF-8 and upload it again."
        ) from e


def _canonical_key(key: str) -> str:
    k = key.strip().lower()
    return ALIASES.get(k, k)


def _records_jsonl(text: str) -> Iterator[tuple[int, Mapping[str, object] | str]]:
    """Yield (line number, record) or (line number, error message)."""
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as e:
            yield lineno, f"Not valid JSON ({e.msg})."
            continue
        if not isinstance(value, dict):
            yield lineno, 'Each line must be a JSON object, like {"input": ...}.'
            continue
        record: dict[str, object] = {}
        for key, val in value.items():
            canon = _canonical_key(str(key))
            # An explicit expected_behavior wins over its alias.
            if canon in record and str(key).strip().lower() in ALIASES:
                continue
            record[canon] = val
        yield lineno, record


def _records_csv(text: str) -> Iterator[tuple[int, Mapping[str, object] | str]]:
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader, None)
    except csv.Error as e:
        raise ImportFileError(f"The CSV header could not be read: {e}.") from e
    if header is None or not any(h.strip() for h in header):
        raise ImportFileError("The CSV is empty or has no header row.")
    names = [_canonical_key(h) for h in header]
    if "expected_behavior" in (h.strip().lower() for h in header):
        # Both columns present: keep expected_behavior, ignore the alias.
        names = [
            "" if h.strip().lower() in ALIASES else n for h, n in zip(header, names, strict=True)
        ]
    missing = [f for f in TEXT_FIELDS if f not in names]
    if missing:
        raise ImportFileError(
            "The CSV header is missing: " + ", ".join(missing) + ". "
            "Expected input, expected_behavior (or label), baseline_output, "
            "candidate_output and optionally category."
        )
    row = 1
    try:
        for values in reader:
            row += 1
            if not any(v.strip() for v in values):
                continue
            if len(values) > len(names):
                yield row, f"Has {len(values)} columns but the header has {len(names)}."
                continue
            yield row, {n: v for n, v in zip(names, values, strict=False) if n}
    except csv.Error as e:
        # Raised for things like a field over the csv module's size limit or an
        # unterminated quote; the reader cannot resume after it.
        raise ImportFileError(f"The CSV could not be read past row {row}: {e}.") from e


def _validate(row: int, record: Mapping[str, object]) -> ImportRow | str:
    problems: list[str] = []
    values: dict[str, str] = {}
    for field in TEXT_FIELDS:
        raw = record.get(field)
        if raw is None:
            problems.append(f"`{field}` is missing")
            continue
        if not isinstance(raw, str):
            problems.append(f"`{field}` must be text")
            continue
        if not raw.strip():
            problems.append(f"`{field}` is empty")
            continue
        if len(raw) > MAX_FIELD_CHARS:
            problems.append(
                f"`{field}` is {len(raw):,} characters; the limit is {MAX_FIELD_CHARS:,}"
            )
            continue
        values[field] = raw
    category = record.get("category")
    if category is not None and not isinstance(category, str):
        problems.append("`category` must be text")
        category = None
    if problems:
        return "; ".join(problems) + "."
    return ImportRow(
        row=row,
        # The case text is trimmed, as the CSV case upload does. Outputs are kept
        # exactly as supplied: they are what gets judged.
        input=values["input"].strip(),
        expected_behavior=values["expected_behavior"].strip(),
        category=(category or "").strip() or None,
        baseline_output=values["baseline_output"],
        candidate_output=values["candidate_output"],
    )


def parse_import(data: bytes, filename: str | None = None) -> ParsedImport:
    """Read and check every row. Raises ``ImportFileError`` for file-level problems."""
    text = decode(data)
    if not text.strip():
        raise ImportFileError("The file is empty.")
    fmt = detect_format(filename, text)
    records = _records_jsonl(text) if fmt == "jsonl" else _records_csv(text)

    rows: list[ImportRow] = []
    errors: list[RowError] = []
    seen: dict[tuple[str, str], int] = {}
    count = 0
    for row, record in records:
        count += 1
        if count > MAX_ROWS:
            raise ImportFileError(
                f"The file has more than {MAX_ROWS} rows. Each row costs two judge "
                "calls on the free Groq quota; split the file and import it in parts."
            )
        if isinstance(record, str):
            errors.append(RowError(row, record))
            continue
        checked = _validate(row, record)
        if isinstance(checked, str):
            errors.append(RowError(row, checked))
            continue
        key = (checked.input, checked.expected_behavior)
        if key in seen:
            errors.append(
                RowError(
                    row,
                    f"Same input and expected behaviour as row {seen[key]}; "
                    "a duplicate would count one case twice.",
                )
            )
            continue
        seen[key] = row
        rows.append(checked)

    if count == 0:
        raise ImportFileError("The file has no rows.")
    return ParsedImport(format=fmt, rows=rows, errors=errors)

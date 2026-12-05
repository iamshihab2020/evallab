"""Read the outputs file and catch the mistakes that need no server to find.

The format is the one the app's Import page takes (``services/importer.py`` in
the API): JSONL or CSV, one case per row, with ``input``, ``expected_behavior``,
``baseline_output``, ``candidate_output`` and an optional ``category``. The
server checks every field and limit and answers row by row; these checks only
save waking a sleeping server for a file that cannot be read at all.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from evallab.client import EvalLabError

# The server's own limit (MAX_FILE_BYTES in the API's services/importer.py).
MAX_FILE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class OutputsFile:
    name: str
    data: bytes


def _is_jsonl(path: Path, text: str) -> bool:
    """As the server decides: by extension, else by a leading ``{``."""
    suffix = path.suffix.lower()
    if suffix in (".jsonl", ".ndjson"):
        return True
    if suffix == ".csv":
        return False
    return text.lstrip().startswith("{")


def read_outputs(path: Path) -> OutputsFile:
    if not path.is_file():
        raise EvalLabError(f"{path}: no such file.")
    data = path.read_bytes()
    if len(data) > MAX_FILE_BYTES:
        raise EvalLabError(
            f"{path}: {len(data) / 1_048_576:.1f} MB; the server takes up to "
            f"{MAX_FILE_BYTES // 1_048_576} MB."
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise EvalLabError(
            f"{path}: not valid UTF-8 (first bad byte at position {e.start})."
        ) from e
    if not text.strip():
        raise EvalLabError(f"{path}: the file is empty.")
    if _is_jsonl(path, text):
        for lineno, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as e:
                raise EvalLabError(f"{path}, line {lineno}: not valid JSON ({e.msg}).") from e
            if not isinstance(record, dict):
                raise EvalLabError(
                    f"{path}, line {lineno}: each line must be a JSON object, "
                    'like {"input": ...}.'
                )
    return OutputsFile(name=path.name, data=data)

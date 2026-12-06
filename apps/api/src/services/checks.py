"""Deterministic checks on one output: values measured without a model.

A judge scoring correctness passes an answer that is right but twice as long,
or full of tables the system prompt forbids. These checks measure that kind of
behaviour directly, so two runs can be compared on it (services/drift.py).

Every check reads only the output text, the output token count and the run's
token limit, plus the test set's output schema when it has one. The result is
stored on the case result as a cache, tagged with ``version`` and the hash of
the schema it used; a value that is missing or out of date is computed again
from the stored output on read (``checks_for``).

Rules, version 1:

- ``chars`` and ``words``: length of the text. Words are runs of non-space.
- ``tokens``: the output token count, or None when unknown (re-judged and
  imported runs store none). It includes hidden reasoning tokens, so it is not
  comparable across models.
- Markdown, outside fenced code blocks: ``md_tables`` (a line holding ``|``
  followed by a ``|---|`` separator line), ``md_headings`` (1-6 ``#`` and a
  space), ``md_list_items`` (``-``, ``*``, ``+`` or ``1.`` and a space) and
  ``md_code_fences`` (blocks opened by three backticks).
- ``json_valid``: the text, with one surrounding code fence removed, parses as
  a JSON object or array. A bare number or string does not count: it would
  make every short answer "valid JSON".
- ``schema_valid``: that JSON matches the test set's schema; None without one.
- ``refusal``: one of a fixed list of English phrases in the first 200
  characters. Crude on purpose: the phrase is stored so a reader can check.
- ``tool_call``: the JSON is ``{"name", "arguments"}`` or
  ``{"tool_calls": [{"function": {"name", "arguments"}}]}``. The first call's
  name and sorted argument keys are kept, with the number of calls.
- ``cut_off``: the output used its whole token budget (tokens >= max_tokens),
  the same rule as the web app's ``lib/cut-off.ts``. None when unknown.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

# Raised whenever a rule below changes; older stored values are recomputed.
CHECKS_VERSION = 1
REFUSAL_WINDOW = 200
REFUSAL_PHRASES = (
    "i can't help with",
    "i cannot help with",
    "i can't assist",
    "i cannot assist",
    "i'm unable to",
    "i am unable to",
    "i won't",
    "as an ai",
)

_FENCE = re.compile(r"^ {0,3}```")
_HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+\.)[ \t]")
_CELL = r"\s*:?-+:?\s*"
_TABLE_SEPARATOR = re.compile(rf"^\s*\|?(?:{_CELL}\|)+(?:{_CELL})?\|?\s*$|^\s*\|{_CELL}\|\s*$")
_WRAPPING_FENCE = re.compile(r"^```[^\n`]*\n(.*)\n```$", re.DOTALL)


# --- text --------------------------------------------------------------------


def _lines_outside_fences(text: str) -> tuple[list[str], int]:
    """The lines that are not inside a fenced code block, and how many blocks."""
    outside: list[str] = []
    blocks = 0
    inside = False
    for line in text.splitlines():
        if _FENCE.match(line):
            if not inside:
                blocks += 1
            inside = not inside
        elif not inside:
            outside.append(line)
    return outside, blocks


def markdown_counts(text: str) -> dict[str, int]:
    lines, blocks = _lines_outside_fences(text)
    tables = sum(
        1
        for above, line in zip(lines, lines[1:], strict=False)
        if "|" in above and "|" in line and _TABLE_SEPARATOR.match(line)
    )
    return {
        "md_tables": tables,
        "md_headings": sum(1 for line in lines if _HEADING.match(line)),
        "md_list_items": sum(1 for line in lines if _LIST_ITEM.match(line)),
        "md_code_fences": blocks,
    }


def strip_fence(text: str) -> str:
    """The text inside one code fence that wraps the whole output, else the text."""
    stripped = text.strip()
    match = _WRAPPING_FENCE.match(stripped)
    return match.group(1) if match else stripped


def parse_json(text: str) -> dict[str, Any] | list[Any] | None:
    """The output as a JSON object or array, or None."""
    try:
        value = json.loads(strip_fence(text))
    except ValueError:
        return None
    return value if isinstance(value, dict | list) else None


def refusal_phrase(text: str) -> str | None:
    """The first refusal phrase near the start of the text, if any."""
    start = text[:REFUSAL_WINDOW].lower().replace("’", "'")
    return next((p for p in REFUSAL_PHRASES if p in start), None)


def tool_call(value: Any) -> dict[str, Any] | None:
    """The first tool call written in the output as JSON: name, argument keys, count."""
    if not isinstance(value, dict):
        return None
    calls: list[Any]
    if isinstance(value.get("tool_calls"), list) and value["tool_calls"]:
        calls = value["tool_calls"]
    elif "name" in value and "arguments" in value:
        calls = [value]
    else:
        return None
    first = calls[0]
    if not isinstance(first, dict):
        return None
    function = first.get("function", first)
    if not isinstance(function, dict) or not isinstance(function.get("name"), str):
        return None
    arguments = function.get("arguments")
    if isinstance(arguments, str):  # the OpenAI wire format sends a JSON string
        try:
            arguments = json.loads(arguments)
        except ValueError:
            arguments = None
    keys = sorted(arguments) if isinstance(arguments, dict) else []
    return {"name": function["name"], "arg_keys": keys, "calls": len(calls)}


def cut_off(tokens: int | None, max_tokens: int | None) -> bool | None:
    if tokens is None or not max_tokens:
        return None
    return tokens >= max_tokens


# --- schema -------------------------------------------------------------------

SCHEMA_KEYWORDS = {"type", "properties", "required", "items", "enum", "additionalProperties"}
# Carry no constraint, so they are accepted and ignored.
SCHEMA_ANNOTATIONS = {"$schema", "title", "description"}
SCHEMA_TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}


def check_schema(schema: Any, path: str = "schema") -> None:
    """Refuse a schema that uses anything outside the supported subset."""
    if not isinstance(schema, dict):
        raise ValueError(f"{path} must be a JSON object.")
    for key, value in schema.items():
        where = f"{path}.{key}"
        if key in SCHEMA_ANNOTATIONS:
            continue
        if key not in SCHEMA_KEYWORDS:
            supported = ", ".join(sorted(SCHEMA_KEYWORDS))
            raise ValueError(f'"{key}" at {path} is not supported. Supported: {supported}.')
        if key == "type":
            types = value if isinstance(value, list) else [value]
            if not types or any(t not in SCHEMA_TYPES for t in types):
                raise ValueError(f"{where} must be one of {', '.join(sorted(SCHEMA_TYPES))}.")
        elif key == "properties":
            if not isinstance(value, dict):
                raise ValueError(f"{where} must be an object of schemas.")
            for name, sub in value.items():
                check_schema(sub, f"{where}.{name}")
        elif key == "required":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ValueError(f"{where} must be a list of property names.")
        elif key == "items":
            check_schema(value, where)
        elif key == "enum":
            if not isinstance(value, list) or not value:
                raise ValueError(f"{where} must be a non-empty list.")
        elif key == "additionalProperties" and not isinstance(value, bool):
            raise ValueError(f"{where} must be true or false here.")


def _is_type(value: Any, name: str) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if isinstance(value, bool):  # a bool is an int in Python, never in JSON
        return False
    if name == "integer":
        return isinstance(value, int) or (isinstance(value, float) and value.is_integer())
    if name == "number":
        return isinstance(value, int | float)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    return isinstance(value, dict)


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return bool(a == b)


def matches_schema(value: Any, schema: Mapping[str, Any]) -> bool:
    """Whether a parsed JSON value matches a schema already passed by check_schema."""
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, t) for t in types):
            return False
    if "enum" in schema and not any(_same(value, e) for e in schema["enum"]):
        return False
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if any(name not in value for name in schema.get("required", [])):
            return False
        if schema.get("additionalProperties") is False and any(k not in properties for k in value):
            return False
        if any(k in value and not matches_schema(value[k], s) for k, s in properties.items()):
            return False
    if isinstance(value, list) and "items" in schema:
        return all(matches_schema(v, schema["items"]) for v in value)
    return True


def schema_hash(schema: Mapping[str, Any] | None) -> str | None:
    if schema is None:
        return None
    text = json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- all checks ---------------------------------------------------------------


def compute_checks(
    output: str | None,
    *,
    tokens: int | None,
    max_tokens: int | None,
    schema: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """Every check on one output, or None when there is no output."""
    if output is None:
        return None
    parsed = parse_json(output)
    phrase = refusal_phrase(output)
    return {
        "version": CHECKS_VERSION,
        "schema_hash": schema_hash(schema),
        "chars": len(output),
        "words": len(output.split()),
        "tokens": tokens,
        **markdown_counts(output),
        "json_valid": parsed is not None,
        "schema_valid": None
        if schema is None
        else parsed is not None and matches_schema(parsed, schema),
        "refusal": phrase is not None,
        "refusal_phrase": phrase,
        "tool_call": tool_call(parsed),
        "cut_off": cut_off(tokens, max_tokens),
    }


def is_fresh(stored: Mapping[str, Any] | None, schema: Mapping[str, Any] | None) -> bool:
    """A stored value made by these rules against this schema."""
    return (
        stored is not None
        and stored.get("version") == CHECKS_VERSION
        and stored.get("schema_hash") == schema_hash(schema)
    )


def checks_for(
    stored: Mapping[str, Any] | None,
    output: str | None,
    *,
    tokens: int | None,
    max_tokens: int | None,
    schema: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """The stored checks when fresh, else the checks computed now."""
    if is_fresh(stored, schema):
        return dict(stored or {})
    return compute_checks(output, tokens=tokens, max_tokens=max_tokens, schema=schema)

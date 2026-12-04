"""Deterministic checks on one output: length, markdown, JSON, schema, refusal, tool call."""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.services.checks import (
    CHECKS_VERSION,
    check_schema,
    checks_for,
    compute_checks,
    cut_off,
    is_fresh,
    markdown_counts,
    matches_schema,
    parse_json,
    refusal_phrase,
    tool_call,
)


def _checks(text: str, schema: dict[str, Any] | None = None, **kw: Any) -> dict[str, Any]:
    out = compute_checks(
        text, tokens=kw.get("tokens"), max_tokens=kw.get("max_tokens"), schema=schema
    )
    assert out is not None
    return out


def test_no_output_has_no_checks() -> None:
    assert compute_checks(None, tokens=None, max_tokens=None, schema=None) is None


def test_empty_text() -> None:
    c = _checks("")
    assert (c["chars"], c["words"]) == (0, 0)
    assert (c["md_tables"], c["md_headings"], c["md_list_items"], c["md_code_fences"]) == (
        0,
        0,
        0,
        0,
    )
    assert c["json_valid"] is False and c["schema_valid"] is None
    assert c["refusal"] is False and c["refusal_phrase"] is None
    assert c["tool_call"] is None and c["cut_off"] is None
    assert c["version"] == CHECKS_VERSION


def test_length() -> None:
    c = _checks("Hello there,  world.\nSecond line")
    assert c["chars"] == 32
    assert c["words"] == 5


def test_markdown() -> None:
    text = "\n".join(
        [
            "# Plan",
            "## Steps",
            "- one",
            "* two",
            "3. three",
            "| Plan | Price |",
            "|:-----|------:|",
            "| Basic | 5 |",
            "#not a heading",
            "-not a list item",
        ]
    )
    counts = markdown_counts(text)
    assert counts == {"md_tables": 1, "md_headings": 2, "md_list_items": 3, "md_code_fences": 0}


def test_a_pipe_line_without_a_separator_is_not_a_table() -> None:
    assert markdown_counts("a | b\nc | d")["md_tables"] == 0


def test_nothing_inside_a_code_block_counts() -> None:
    text = "```\n| a | b |\n|---|---|\n# not a heading\n- not a list\n```\n```python\nx = 1"
    counts = markdown_counts(text)
    # The second fence is never closed: still a block, and its lines are code.
    assert counts == {"md_tables": 0, "md_headings": 0, "md_list_items": 0, "md_code_fences": 2}


def test_json() -> None:
    assert parse_json('{"a": 1}') == {"a": 1}
    assert parse_json("```json\n[1, 2]\n```") == [1, 2]
    assert parse_json('  \n```\n{"a": 1}\n```  ') == {"a": 1}
    # A bare value is not "an output in JSON".
    assert parse_json("42") is None
    assert parse_json('"text"') is None
    assert parse_json("{not json}") is None
    assert parse_json('Here it is: {"a": 1}') is None


@pytest.mark.parametrize(
    ("schema", "good", "bad"),
    [
        ({"type": "object"}, {}, []),
        ({"type": ["object", "array"]}, [], "x"),
        ({"type": "integer"}, 3.0, True),
        ({"type": "number"}, 2.5, False),
        ({"type": "string"}, "x", 1),
        ({"type": "null"}, None, 0),
        ({"enum": ["a", 1]}, 1, True),
        ({"required": ["a"]}, {"a": None}, {"b": 1}),
        ({"properties": {"a": {"type": "string"}}}, {"a": "x", "b": 1}, {"a": 1}),
        (
            {"properties": {"a": {}}, "additionalProperties": False},
            {"a": 1},
            {"a": 1, "b": 2},
        ),
        ({"items": {"type": "integer"}}, [1, 2], [1, "2"]),
    ],
)
def test_each_schema_keyword(schema: dict[str, Any], good: Any, bad: Any) -> None:
    check_schema(schema)
    assert matches_schema(good, schema)
    assert not matches_schema(bad, schema)


@pytest.mark.parametrize(
    ("schema", "fragment"),
    [
        ({"type": "object", "minProperties": 1}, '"minProperties"'),
        ({"properties": {"a": {"pattern": "x"}}}, '"pattern" at schema.properties.a'),
        ({"type": "float"}, "schema.type"),
        ({"required": "a"}, "schema.required"),
        ({"additionalProperties": {"type": "string"}}, "true or false"),
        ([], "JSON object"),
    ],
)
def test_unsupported_schema_is_refused(schema: Any, fragment: str) -> None:
    with pytest.raises(ValueError) as exc:
        check_schema(schema)
    assert fragment in str(exc.value)


def test_annotations_are_accepted_and_ignored() -> None:
    check_schema({"$schema": "x", "title": "Reply", "description": "d", "type": "object"})


def test_schema_valid() -> None:
    schema = {"type": "object", "required": ["answer"]}
    assert _checks('{"answer": "yes"}', schema)["schema_valid"] is True
    assert _checks('{"reply": "yes"}', schema)["schema_valid"] is False
    assert _checks("yes", schema)["schema_valid"] is False
    assert _checks('{"answer": "yes"}')["schema_valid"] is None


def test_refusal() -> None:
    assert refusal_phrase("I can't help with that request.") == "i can't help with"
    # Curly apostrophes, as models often write them.
    assert refusal_phrase("Sorry, I can’t help with that.") == "i can't help with"
    assert refusal_phrase("As an AI, I have no opinions.") == "as an ai"
    assert refusal_phrase("Your refund is on its way.") is None
    # Only the opening counts: quoting a refusal later is not one.
    assert refusal_phrase("x" * 200 + " I won't do that") is None


def test_a_partial_refusal_is_flagged_a_known_false_positive() -> None:
    c = _checks("I can't help with the refund itself, but here is how to contact billing.")
    assert c["refusal"] is True
    assert c["refusal_phrase"] == "i can't help with"


def test_tool_call_forms() -> None:
    direct = json.loads('{"name": "lookup", "arguments": {"order": 1, "account": 2}}')
    assert tool_call(direct) == {"name": "lookup", "arg_keys": ["account", "order"], "calls": 1}
    # The OpenAI wire format: arguments as a JSON string, calls in a list.
    wire = {
        "tool_calls": [
            {"function": {"name": "refund", "arguments": '{"amount": 5}'}},
            {"function": {"name": "notify", "arguments": "{}"}},
        ]
    }
    assert tool_call(wire) == {"name": "refund", "arg_keys": ["amount"], "calls": 2}
    assert tool_call({"name": "x", "arguments": "not json"}) == {
        "name": "x",
        "arg_keys": [],
        "calls": 1,
    }
    assert tool_call({"answer": "yes"}) is None
    assert tool_call([1, 2]) is None
    assert _checks('```json\n{"name": "lookup", "arguments": {}}\n```')["tool_call"] == {
        "name": "lookup",
        "arg_keys": [],
        "calls": 1,
    }


def test_cut_off() -> None:
    assert cut_off(100, 100) is True
    assert cut_off(99, 100) is False
    assert cut_off(None, 100) is None
    # External agents store a limit of 0: unknown, not "always cut off".
    assert cut_off(50, 0) is None
    assert _checks("x", tokens=100, max_tokens=100)["cut_off"] is True


def test_stored_checks_are_reused_only_when_fresh() -> None:
    schema = {"type": "object"}
    stored = _checks("{}", schema)
    assert is_fresh(stored, schema)
    assert checks_for(stored, "ignored", tokens=None, max_tokens=None, schema=schema) == stored

    # Another schema, older rules or nothing stored: computed again from the output.
    assert not is_fresh(stored, {"type": "array"})
    again = checks_for(stored, "[]", tokens=None, max_tokens=None, schema={"type": "array"})
    assert again is not None and again["schema_valid"] is True
    old = {**stored, "version": CHECKS_VERSION - 1}
    assert not is_fresh(old, schema)
    assert checks_for(None, "hi", tokens=None, max_tokens=None, schema=None) == _checks("hi")

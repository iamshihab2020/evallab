"""The import file parser: both formats, every row rule, and the file limits."""

from __future__ import annotations

import json

import pytest

from src.services import importer
from src.services.importer import ImportFileError, parse_import

ROW = {
    "input": "Where is my order 1182?",
    "expected_behavior": "Gives the tracking status and a delivery date.",
    "category": "orders",
    "baseline_output": "Your order shipped Monday.",
    "candidate_output": "Order 1182 is in transit.",
}
HEADER = "input,expected_behavior,category,baseline_output,candidate_output"


def _jsonl(*rows: dict[str, object]) -> bytes:
    return "\n".join(json.dumps(r) for r in rows).encode()


def _csv(*lines: str) -> bytes:
    return "\n".join(lines).encode()


def _row(n: int, **changes: object) -> dict[str, object]:
    return {**ROW, "input": f"question {n}", **changes}


# --- valid files -----------------------------------------------------------


def test_jsonl_valid_file() -> None:
    parsed = parse_import(_jsonl(_row(1), _row(2)), "outputs.jsonl")
    assert parsed.format == "jsonl"
    assert parsed.errors == []
    assert [r.input for r in parsed.rows] == ["question 1", "question 2"]
    assert parsed.rows[0].category == "orders"
    assert parsed.rows[0].row == 1


def test_csv_valid_file_with_quoted_commas_and_newlines() -> None:
    data = _csv(
        HEADER,
        '"Hi, where is it?","Answers politely",orders,"Line one\nline two","It ships, soon"',
    )
    parsed = parse_import(data, "outputs.csv")
    assert parsed.format == "csv"
    assert parsed.errors == []
    row = parsed.rows[0]
    assert row.input == "Hi, where is it?"
    assert row.baseline_output == "Line one\nline two"
    assert row.row == 2  # the header is row 1


def test_outputs_are_kept_exactly_but_case_text_is_trimmed() -> None:
    parsed = parse_import(_jsonl(_row(1, input="  q  ", baseline_output="  spaced\n")), "x.jsonl")
    assert parsed.rows[0].input == "q"
    assert parsed.rows[0].baseline_output == "  spaced\n"


def test_label_is_accepted_for_expected_behavior() -> None:
    row = {k: v for k, v in _row(1).items() if k != "expected_behavior"}
    row["label"] = "refund"
    parsed = parse_import(_jsonl(row), "x.jsonl")
    assert parsed.rows[0].expected_behavior == "refund"

    csv_data = _csv("input,label,baseline_output,candidate_output", "q,refund,a,b")
    assert parse_import(csv_data, "x.csv").rows[0].expected_behavior == "refund"


def test_explicit_expected_behavior_wins_over_label() -> None:
    row = {"label": "from label", **_row(1)}
    assert (
        parse_import(_jsonl(row), "x.jsonl").rows[0].expected_behavior == ROW["expected_behavior"]
    )


def test_utf8_bom_is_stripped() -> None:
    data = "\ufeff".encode() + _csv(HEADER, "q,e,,a,b")
    parsed = parse_import(data, "x.csv")
    assert parsed.errors == []
    assert parsed.rows[0].category is None


def test_unknown_fields_and_blank_lines_are_ignored() -> None:
    data = _jsonl(_row(1, extra="ignored")) + b"\n\n" + _jsonl(_row(2))
    parsed = parse_import(data, "x.jsonl")
    assert len(parsed.rows) == 2
    assert parsed.rows[1].row == 3


def test_format_is_sniffed_without_an_extension() -> None:
    assert parse_import(_jsonl(_row(1)), None).format == "jsonl"
    assert parse_import(_csv(HEADER, "q,e,,a,b"), None).format == "csv"


# --- row errors ------------------------------------------------------------


def test_one_bad_row_is_reported_with_its_number() -> None:
    parsed = parse_import(_jsonl(_row(1), _row(2, candidate_output="   ")), "x.jsonl")
    assert len(parsed.rows) == 1
    assert len(parsed.errors) == 1
    assert parsed.errors[0].row == 2
    assert "`candidate_output` is empty" in parsed.errors[0].message


def test_all_problems_in_a_row_are_listed() -> None:
    parsed = parse_import(_jsonl({"input": "q"}), "x.jsonl")
    message = parsed.errors[0].message
    for field in ("expected_behavior", "baseline_output", "candidate_output"):
        assert f"`{field}` is missing" in message


def test_non_text_values_are_errors() -> None:
    parsed = parse_import(_jsonl(_row(1, baseline_output=42, category=7)), "x.jsonl")
    message = parsed.errors[0].message
    assert "`baseline_output` must be text" in message
    assert "`category` must be text" in message


def test_bad_json_line_and_non_object_line() -> None:
    data = _jsonl(_row(1)) + b"\n{not json\n[1, 2]"
    parsed = parse_import(data, "x.jsonl")
    assert [e.row for e in parsed.errors] == [2, 3]
    assert "Not valid JSON" in parsed.errors[0].message
    assert "JSON object" in parsed.errors[1].message


def test_duplicate_case_is_an_error_naming_the_first_row() -> None:
    parsed = parse_import(_jsonl(_row(1), _row(2), _row(1)), "x.jsonl")
    assert [e.row for e in parsed.errors] == [3]
    assert "row 1" in parsed.errors[0].message


def test_csv_row_with_too_many_columns() -> None:
    parsed = parse_import(_csv(HEADER, "q,e,c,a,b,extra"), "x.csv")
    assert parsed.errors[0].row == 2
    assert "columns" in parsed.errors[0].message


def test_oversized_field_is_an_error() -> None:
    long = "x" * (importer.MAX_FIELD_CHARS + 1)
    parsed = parse_import(_jsonl(_row(1, candidate_output=long)), "x.jsonl")
    assert "limit is 8,000" in parsed.errors[0].message


# --- file errors -----------------------------------------------------------


def test_csv_missing_header_column() -> None:
    with pytest.raises(ImportFileError, match="candidate_output"):
        parse_import(_csv("input,expected_behavior,baseline_output", "q,e,a"), "x.csv")


def test_non_utf8_bytes_are_refused() -> None:
    data = _csv(HEADER) + b"\nq,caf\xe9,,a,b"
    with pytest.raises(ImportFileError, match="not valid UTF-8"):
        parse_import(data, "x.csv")


def test_empty_file_and_file_with_no_rows() -> None:
    with pytest.raises(ImportFileError, match="empty"):
        parse_import(b"  \n", "x.jsonl")
    with pytest.raises(ImportFileError, match="no rows"):
        parse_import(_csv(HEADER), "x.csv")


def test_too_many_rows() -> None:
    data = _jsonl(*(_row(i) for i in range(importer.MAX_ROWS + 1)))
    with pytest.raises(ImportFileError, match="more than 300 rows"):
        parse_import(data, "x.jsonl")
    # Exactly at the limit is fine.
    assert len(parse_import(_jsonl(*(_row(i) for i in range(importer.MAX_ROWS))), "x").rows) == 300


def test_file_over_the_size_limit() -> None:
    with pytest.raises(ImportFileError, match="limit is 2 MB"):
        parse_import(b"x" * (importer.MAX_FILE_BYTES + 1), "x.csv")

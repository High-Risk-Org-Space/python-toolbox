"""Unit tests for utils.format_converter edge cases."""

from __future__ import annotations

import json
import re

import pytest

from utils.format_converter import (
    convert_structured_text,
    regex_preview_replace,
    transform_encoding,
)


def test_convert_yaml_dates_and_datetimes_to_json():
    yaml_text = "release: 2026-01-15\ncreated_at: 2026-01-15T10:30:00Z\n"
    out = convert_structured_text(yaml_text, "yaml", "json")
    parsed = json.loads(out)
    assert parsed["release"] == "2026-01-15"
    assert parsed["created_at"].startswith("2026-01-15T10:30:00")


def test_convert_structured_text_csv_edge_cases():
    # Single dict becomes a one-row CSV
    single = convert_structured_text('{"a": 1, "b": "x"}', "json", "csv")
    assert single.splitlines() == ["a,b", "1,x"]

    # Ragged objects produce union of keys in first-seen order
    ragged = convert_structured_text('[{"a": 1}, {"b": 2, "a": 3}]', "json", "csv")
    assert ragged.splitlines() == ["a,b", "1,", "3,2"]

    # Empty list produces empty CSV string
    assert convert_structured_text("[]", "json", "csv") == ""

    # CSV round-trip back to JSON
    csv_in = "name,role\nAlice,Admin\nBob,User\n"
    parsed = json.loads(convert_structured_text(csv_in, "csv", "json"))
    assert parsed == [{"name": "Alice", "role": "Admin"}, {"name": "Bob", "role": "User"}]


def test_convert_structured_text_validation_errors():
    with pytest.raises(ValueError, match="Unsupported source format"):
        convert_structured_text("{}", "toml", "json")
    with pytest.raises(ValueError, match="Unsupported target format"):
        convert_structured_text("{}", "json", "xml")
    with pytest.raises(ValueError, match="CSV output requires"):
        convert_structured_text("[1, 2, 3]", "json", "csv")


def test_transform_encoding_base64_and_url_edge_cases():
    sample = "héllo / world?a=1&b=2"
    encoded = transform_encoding(sample, "base64_encode")
    # Multiline/whitespace-wrapped Base64 should decode cleanly
    wrapped = f"  {encoded[:6]}\n{encoded[6:]}  "
    assert transform_encoding(wrapped, "base64_decode") == sample

    # Invalid Base64 characters must raise ValueError instead of silently stripping them
    with pytest.raises(ValueError):
        transform_encoding("a!G!V!s!b!G!8!=", "base64_decode")
    with pytest.raises(ValueError):
        transform_encoding("not@valid#base64!", "base64_decode")

    url_enc = transform_encoding("a/b c+d?e=f", "url_encode")
    assert url_enc == "a%2Fb%20c%2Bd%3Fe%3Df"
    assert transform_encoding(url_enc, "url_decode") == "a/b c+d?e=f"

    with pytest.raises(ValueError, match="Unsupported encoding operation"):
        transform_encoding("abc", "rot13")


def test_regex_preview_replace_flags_and_errors():
    res_ci = regex_preview_replace("Foo foo FOO", "foo", "bar", ignore_case=True)
    assert res_ci == {"match_count": 3, "matches": ["Foo", "foo", "FOO"], "replaced_text": "bar bar bar"}

    res_ml = regex_preview_replace("a\nb\nc", r"^[a-z]$", r"[\g<0>]", multiline=True)
    assert res_ml["match_count"] == 3
    assert res_ml["replaced_text"] == "[a]\n[b]\n[c]"

    res_dotall = regex_preview_replace("start\nend", r"start.*end", "done", dotall=True)
    assert res_dotall["match_count"] == 1
    assert res_dotall["replaced_text"] == "done"

    res_none = regex_preview_replace("hello", r"\d+", "X")
    assert res_none == {"match_count": 0, "matches": [], "replaced_text": "hello"}

    with pytest.raises(re.error):
        regex_preview_replace("hello", r"[unclosed")

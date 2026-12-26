"""Unit tests for utils.security_scanner."""

from __future__ import annotations

from pathlib import Path

from utils.security_scanner import scan_directory


def test_scan_directory_detects_sensitive_patterns(tmp_path: Path):
    sample = tmp_path / "config.py"
    # Build tokens dynamically so static scanners do not flag test fixtures
    aws_key = "AKIA" + "1234567890ABCDEF"
    priv_header = "-----BEGIN " + "RSA PRIVATE KEY-----"
    sample.write_text(
        f"api_key = 'demo_token_123'\n"
        f"AWS = '{aws_key}'\n"
        f"{priv_header}\n"
        f"contact = 'user@example.com'\n",
        encoding="utf-8",
    )

    findings = scan_directory(str(tmp_path))
    types = {f["type"] for f in findings}
    assert types == {"api_key", "aws_access_key", "private_key", "email"}
    lines_by_type = {f["type"]: f["line"] for f in findings}
    assert lines_by_type == {
        "api_key": 1,
        "aws_access_key": 2,
        "private_key": 3,
        "email": 4,
    }


def test_scan_directory_respects_include_subfolders(tmp_path: Path):
    sub = tmp_path / "nested"
    sub.mkdir()
    (tmp_path / "root.txt").write_text("root@example.com\n", encoding="utf-8")
    (sub / "child.txt").write_text("child@example.com\n", encoding="utf-8")

    shallow = scan_directory(str(tmp_path), include_subfolders=False)
    assert [f["match"] for f in shallow] == ["root@example.com"]

    deep = scan_directory(str(tmp_path), include_subfolders=True)
    assert sorted(f["match"] for f in deep) == ["child@example.com", "root@example.com"]


def test_scan_directory_api_key_whitespace_variants(tmp_path: Path):
    sample = tmp_path / "settings.py"
    sample.write_text(
        "api_key='tok_a'\n"
        "api_key = 'tok_b'\n"
        "api_key: \"tok_c\"\n"
        "api_key : 'tok_d'\n"
        "note = \"mention api_key 'not_an_assignment'\"\n",
        encoding="utf-8",
    )

    findings = scan_directory(str(tmp_path))
    api_lines = sorted(f["line"] for f in findings if f["type"] == "api_key")
    assert api_lines == [1, 2, 3, 4]


def test_scan_directory_empty_and_missing(tmp_path: Path):
    assert scan_directory(str(tmp_path)) == []
    assert scan_directory(str(tmp_path / "missing")) == []

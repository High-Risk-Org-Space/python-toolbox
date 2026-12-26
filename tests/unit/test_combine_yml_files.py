"""Unit tests for standalone.combine_yml_files and CombineYAMLStrategy filtering."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from standalone.combine_yml_files import combine_yml_files


def test_combine_yml_files_ignores_non_yaml_and_skips_existing_output(tmp_path: Path):
    (tmp_path / "alpha.yml").write_text("a: 1\n", encoding="utf-8")
    (tmp_path / "beta.yaml").write_text("b: 2\n", encoding="utf-8")
    (tmp_path / "ignore.txt").write_text("::: not yaml :::\n", encoding="utf-8")

    # First run writes combined.yml
    msg1 = combine_yml_files(str(tmp_path))
    expected_out = tmp_path / "combined.yml"
    assert str(expected_out) in msg1
    data1 = yaml.safe_load(expected_out.read_text(encoding="utf-8"))
    assert data1 == {"alpha": {"a": 1}, "beta": {"b": 2}}

    # Second run skips existing combined.yml and reports the actual randomized filename
    msg2 = combine_yml_files(str(tmp_path))
    match = re.search(r"Output saved to (.+)$", msg2)
    assert match is not None
    actual_out = Path(match.group(1))
    assert actual_out != expected_out
    assert actual_out.is_file()
    data2 = yaml.safe_load(actual_out.read_text(encoding="utf-8"))
    assert "combined" not in data2
    assert data2 == {"alpha": {"a": 1}, "beta": {"b": 2}}


def test_combine_yml_files_empty_and_invalid_directory(tmp_path: Path):
    (tmp_path / "notes.txt").write_text("plain text", encoding="utf-8")
    msg = combine_yml_files(str(tmp_path))
    assert "No YAML files found" in msg
    assert not (tmp_path / "combined.yml").exists()

    missing = tmp_path / "does_not_exist"
    assert "not a valid directory" in combine_yml_files(str(missing))

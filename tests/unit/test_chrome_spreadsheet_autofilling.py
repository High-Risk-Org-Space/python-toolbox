"""Unit tests for automation.chrome_spreadsheet_autofilling CSV validation."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest

from automation.chrome_spreadsheet_autofilling import run_automation


def test_run_automation_missing_csv_raises_file_not_found(tmp_path: Path):
    missing = tmp_path / "does_not_exist.csv"
    with pytest.raises(FileNotFoundError, match="CSV file does not exist"):
        asyncio.run(run_automation("1", str(missing), logging.getLogger("test")))


def test_run_automation_empty_csv_raises_value_error(tmp_path: Path):
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="Old URL"):
        asyncio.run(run_automation("1", str(empty_csv), logging.getLogger("test")))


def test_run_automation_missing_required_columns_raises_value_error(tmp_path: Path):
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("Old URL,Other\n/a,/b\n", encoding="utf-8")
    with pytest.raises(ValueError, match="New URL"):
        asyncio.run(run_automation("2", str(bad_csv), logging.getLogger("test")))

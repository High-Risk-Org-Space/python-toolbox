"""Unit tests for smart workspace cleanup."""

from __future__ import annotations

from pathlib import Path

from utils.cleanup import cleanup, format_cleanup_preview, inspect_cleanup_targets


def test_cleanup_on_empty_instance_skips_warning(tmp_path: Path):
    targets = [
        ("data", str(tmp_path / "data")),
        ("temp", str(tmp_path / "temp")),
        ("work", str(tmp_path / "work")),
    ]

    msg = cleanup(confirm_delete=False, targets=targets)
    assert "Nothing to clean" in msg
    assert (tmp_path / "data").is_dir()
    assert (tmp_path / "temp").is_dir()
    assert (tmp_path / "work").is_dir()


def test_cleanup_preview_lists_items_without_deleting(tmp_path: Path):
    data_dir = tmp_path / "data"
    temp_dir = tmp_path / "temp"
    work_dir = tmp_path / "work"
    (data_dir / "nested").mkdir(parents=True)
    (data_dir / "nested" / "old_report.csv").write_text("a,b,c\n1,2,3\n", encoding="utf-8")
    temp_dir.mkdir()
    (temp_dir / "cache.tmp").write_bytes(b"x" * 2048)

    targets = [
        ("data", str(data_dir)),
        ("temp", str(temp_dir)),
        ("work", str(work_dir)),
    ]

    summaries = inspect_cleanup_targets(targets=targets)
    preview = format_cleanup_preview(summaries)
    assert "old_report.csv" in preview
    assert "cache.tmp" in preview
    assert "[work]" not in preview  # empty/missing folder not listed as having data

    msg = cleanup(confirm_delete=False, targets=targets)
    assert "Preview only" in msg
    assert (data_dir / "nested" / "old_report.csv").exists()
    assert (temp_dir / "cache.tmp").exists()


def test_cleanup_confirmed_removes_populated_folders_and_recreates(tmp_path: Path):
    data_dir = tmp_path / "data"
    temp_dir = tmp_path / "temp"
    work_dir = tmp_path / "work"
    data_dir.mkdir()
    (data_dir / "keep_nothing.txt").write_text("hello", encoding="utf-8")

    targets = [
        ("data", str(data_dir)),
        ("temp", str(temp_dir)),
        ("work", str(work_dir)),
    ]

    msg = cleanup(confirm_delete=True, targets=targets)
    assert "Cleanup complete" in msg
    assert "1 file(s)" in msg
    assert data_dir.is_dir() and list(data_dir.iterdir()) == []
    assert temp_dir.is_dir()
    assert work_dir.is_dir()

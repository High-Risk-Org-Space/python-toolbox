"""Unit tests for utils.duplicate_finder edge cases and cleanup safety."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from utils.duplicate_finder import (
    PARTIAL_HASH_BYTES,
    _unique_quarantine_dest,
    clean_duplicates,
    find_duplicates,
)


def test_find_duplicates_raises_for_missing_directory(tmp_path: Path):
    with pytest.raises(NotADirectoryError):
        find_duplicates(str(tmp_path / "does_not_exist"))


def test_clean_duplicates_validates_mode_and_keep(tmp_path: Path):
    with pytest.raises(ValueError, match="Unsupported mode"):
        clean_duplicates(str(tmp_path), mode="invalid")
    with pytest.raises(ValueError, match="Unsupported keep"):
        clean_duplicates(str(tmp_path), keep="random")


def test_min_size_bytes_and_empty_files(tmp_path: Path):
    (tmp_path / "e1.txt").write_bytes(b"")
    (tmp_path / "e2.txt").write_bytes(b"")

    default_report = find_duplicates(str(tmp_path))
    assert default_report.scanned_files == 2
    assert default_report.groups == []

    zero_min_report = find_duplicates(str(tmp_path), min_size_bytes=0)
    assert len(zero_min_report.groups) == 1
    assert zero_min_report.duplicate_file_count == 1
    assert zero_min_report.reclaimable_bytes == 0


def test_recursive_false_skips_subdirectories(tmp_path: Path):
    sub = tmp_path / "nested"
    sub.mkdir()
    (tmp_path / "a.txt").write_bytes(b"same-bytes")
    (sub / "b.txt").write_bytes(b"same-bytes")

    non_recursive = find_duplicates(str(tmp_path), recursive=False)
    assert non_recursive.groups == []

    recursive = find_duplicates(str(tmp_path), recursive=True)
    assert len(recursive.groups) == 1


def test_partial_hash_collision_distinguished_by_full_hash(tmp_path: Path):
    prefix = b"A" * PARTIAL_HASH_BYTES
    (tmp_path / "one.bin").write_bytes(prefix + b"tail-1")
    (tmp_path / "two.bin").write_bytes(prefix + b"tail-2")
    (tmp_path / "two_copy.bin").write_bytes(prefix + b"tail-2")

    report = find_duplicates(str(tmp_path))
    assert len(report.groups) == 1
    basenames = sorted(Path(p).name for p in report.groups[0].files)
    assert basenames == ["two.bin", "two_copy.bin"]


def test_keep_strategies_oldest_newest_and_delete_mode(tmp_path: Path):
    older = tmp_path / "older.txt"
    newer = tmp_path / "newer.txt"
    older.write_bytes(b"duplicate-payload")
    newer.write_bytes(b"duplicate-payload")
    os.utime(older, (1_000_000, 1_000_000))
    os.utime(newer, (2_000_000, 2_000_000))

    preview_oldest = clean_duplicates(str(tmp_path), mode="preview", keep="oldest")
    assert Path(preview_oldest.groups[0].kept_file) == older.resolve()

    preview_newest = clean_duplicates(str(tmp_path), mode="preview", keep="newest")
    assert Path(preview_newest.groups[0].kept_file) == newer.resolve()

    deleted = clean_duplicates(str(tmp_path), mode="delete", keep="newest")
    assert deleted.errors == []
    assert newer.exists()
    assert not older.exists()


def test_custom_quarantine_dir_inside_scan_root_is_excluded(tmp_path: Path):
    (tmp_path / "a.txt").write_bytes(b"payload-12345")
    (tmp_path / "b.txt").write_bytes(b"payload-12345")
    custom_q = tmp_path / "my_quarantine"

    first = clean_duplicates(
        str(tmp_path),
        mode="quarantine",
        keep="shortest_path",
        quarantine_dir=str(custom_q),
    )
    assert len(first.groups) == 1
    assert (tmp_path / "a.txt").exists()
    assert not (tmp_path / "b.txt").exists()
    assert (custom_q / "b.txt").exists()

    # Re-running quarantine against the same root must not scan custom_q
    second = clean_duplicates(
        str(tmp_path),
        mode="quarantine",
        keep="shortest_path",
        quarantine_dir=str(custom_q),
    )
    assert second.groups == []
    assert (tmp_path / "a.txt").exists()
    assert (custom_q / "b.txt").exists()


def test_unique_quarantine_dest_avoids_existing_files_and_broken_symlinks(tmp_path: Path):
    q_root = tmp_path / "q"
    q_root.mkdir()
    src = tmp_path / "dup.txt"
    src.write_bytes(b"x")

    (q_root / "dup.txt").write_bytes(b"existing")
    dangling = q_root / "dup_1.txt"
    os.symlink(tmp_path / "nonexistent_target", dangling)

    dest = _unique_quarantine_dest(q_root, tmp_path, src)
    assert dest == q_root / "dup_2.txt"


def test_clean_duplicates_records_error_if_file_vanishes_before_keep_pick(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    (tmp_path / "a.txt").write_bytes(b"vanish-test")
    (tmp_path / "b.txt").write_bytes(b"vanish-test")

    def _missing_mtime(path: str) -> float:
        raise FileNotFoundError(f"gone: {path}")

    monkeypatch.setattr(os.path, "getmtime", _missing_mtime)
    report = clean_duplicates(str(tmp_path), mode="delete", keep="oldest")
    assert len(report.errors) == 1
    assert (tmp_path / "a.txt").exists()
    assert (tmp_path / "b.txt").exists()

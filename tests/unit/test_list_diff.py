"""Unit tests for edge cases in utils.list_diff."""

from pathlib import Path

import pytest

from utils.list_diff import compare_file_sets


def test_regex_alternation_and_optional_capture_groups(tmp_path: Path):
    f1 = tmp_path / "a.html"
    f2 = tmp_path / "b.html"
    f1.write_text('<a href="https://example.com/1">1</a>\n<img src="img1.png">', encoding="utf-8")
    f2.write_text('<img src="img1.png">\n<img src="img2.png">', encoding="utf-8")

    report = compare_file_sets(
        file_paths=[str(f1), str(f2)],
        regex_pattern=r'href="([^"]+)"|src="([^"]+)"',
    )

    assert report.common_items == ["img1.png"]
    assert report.unique_by_file[str(f1)] == ["https://example.com/1"]
    assert report.unique_by_file[str(f2)] == ["img2.png"]


def test_regex_without_capture_groups_or_unmatched_optional_group(tmp_path: Path):
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f1.write_text("item-1 item-2", encoding="utf-8")
    f2.write_text("item-2 item-3", encoding="utf-8")

    plain_match = compare_file_sets(file_paths=[str(f1), str(f2)], regex_pattern=r"item-\d+")
    assert plain_match.common_items == ["item-2"]
    assert plain_match.missing_by_file[str(f1)] == ["item-3"]

    opt_match = compare_file_sets(file_paths=[str(f1), str(f2)], regex_pattern=r"item-(\d+)|(unmatched)")
    assert opt_match.common_items == ["2"]
    assert opt_match.unique_by_file[str(f1)] == ["1"]

    fallback_match = compare_file_sets(file_paths=[str(f1), str(f2)], regex_pattern=r"item-\d+(?:-(opt))?")
    assert fallback_match.common_items == ["item-2"]


def test_duplicate_file_paths_are_deduplicated(tmp_path: Path):
    f1 = tmp_path / "a.txt"
    f2 = tmp_path / "b.txt"
    f1.write_text("alpha\nbeta\n", encoding="utf-8")
    f2.write_text("beta\ngamma\n", encoding="utf-8")

    with pytest.raises(ValueError):
        compare_file_sets(file_paths=[str(f1), str(f1)])

    with pytest.raises(ValueError):
        compare_file_sets(file_paths=[str(f1), str(tmp_path / "." / "a.txt")])

    report = compare_file_sets(file_paths=[str(f1), str(f1), str(f2)])
    assert report.files == [str(f1.resolve()), str(f2.resolve())]
    assert report.common_items == ["beta"]
    assert report.missing_by_file[str(f1.resolve())] == ["gamma"]


def test_three_file_common_unique_and_missing(tmp_path: Path):
    f1 = tmp_path / "f1.txt"
    f2 = tmp_path / "f2.txt"
    f3 = tmp_path / "f3.txt"
    f1.write_text("shared\na_b\nonly_a\n", encoding="utf-8")
    f2.write_text("shared\na_b\nonly_b\n", encoding="utf-8")
    f3.write_text("shared\nonly_c\n", encoding="utf-8")

    report = compare_file_sets(file_paths=[str(f1), str(f2), str(f3)])
    assert report.common_items == ["shared"]
    assert report.total_union_count == 5
    assert report.unique_by_file[str(f1.resolve())] == ["only_a"]
    assert report.unique_by_file[str(f2.resolve())] == ["only_b"]
    assert report.unique_by_file[str(f3.resolve())] == ["only_c"]
    assert report.missing_by_file[str(f3.resolve())] == ["a_b", "only_a", "only_b"]


def test_directory_extension_normalization_bom_and_blank_lines(tmp_path: Path):
    f1 = tmp_path / "1.txt"
    f2 = tmp_path / "2.txt"
    (tmp_path / "ignored.md").write_text("skip\n", encoding="utf-8")
    f1.write_bytes("\ufeffalpha\n\n  beta  \n".encode("utf-8"))
    f2.write_text("beta\n\ngamma\n", encoding="utf-8")

    report = compare_file_sets(directory=str(tmp_path), extension="txt")
    assert report.files == [str(f1.resolve()), str(f2.resolve())]
    assert report.common_items == ["beta"]
    assert report.total_union_count == 3

    all_ext = compare_file_sets(directory=str(tmp_path), extension="")
    assert len(all_ext.files) == 3


def test_error_conditions(tmp_path: Path):
    missing_dir = tmp_path / "does_not_exist"
    with pytest.raises(NotADirectoryError):
        compare_file_sets(directory=str(missing_dir))

    existing = tmp_path / "only.txt"
    existing.write_text("one\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        compare_file_sets(file_paths=[str(existing), str(tmp_path / "missing.txt")])

    with pytest.raises(ValueError):
        compare_file_sets(file_paths=[str(existing)])

    with pytest.raises(ValueError):
        compare_file_sets(directory=str(tmp_path), extension=".log")

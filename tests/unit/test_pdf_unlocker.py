"""Unit tests for core.pdf and utils.pdf_unlocker."""

from __future__ import annotations

from pathlib import Path
import pytest
from pypdf import PdfReader, PdfWriter

from core.pdf import PDFUnlocker
from utils.pdf_unlocker import unlock_pdfs


def _make_pdf(path: Path, password: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    if password is not None:
        writer.encrypt(password)
    with path.open("wb") as f:
        writer.write(f)
    return path


def test_load_passwords_deduplicates_file_and_inline(tmp_path: Path):
    pw_file = tmp_path / "passwords.txt"
    pw_file.write_text("alpha\n\nbeta\nalpha\n", encoding="utf-8")

    result = PDFUnlocker.load_passwords(
        passwords_file=str(pw_file),
        passwords=["beta\ngamma", "delta"],
    )
    assert result == ["alpha", "beta", "gamma", "delta"]


def test_mask_password():
    assert PDFUnlocker.mask_password("") == "<empty>"
    assert PDFUnlocker.mask_password("ab") == "**"
    assert PDFUnlocker.mask_password("Secret99!") == "S*******!"


def test_unlock_single_pdf_with_output_subfolder_prefix_suffix(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "tax_2022.pdf", password="OldPassword1!")

    # Quoted path verifies normalize_path integration
    report = unlock_pdfs(
        target_path=f'"{pdf_path}"',
        passwords=["wrong", "OldPassword1!", "other"],
        output_subfolder="unlocked",
        output_prefix="clean_",
        output_suffix="_open",
    )

    assert report.unlocked_count == 1
    entry = report.entries[0]
    assert entry.status == "unlocked"
    assert entry.password == "OldPassword1!"
    expected = tmp_path / "unlocked" / "clean_tax_2022_open.pdf"
    assert Path(entry.output_path) == expected
    assert expected.exists()
    assert not PdfReader(str(expected)).is_encrypted
    # Original remains untouched and still encrypted
    assert PdfReader(str(pdf_path)).is_encrypted


def test_unlock_moves_original_to_subfolder_and_places_unlocked_in_place(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "statement.pdf", password="Pass1")

    report = unlock_pdfs(
        target_path=str(pdf_path),
        passwords=["Pass1"],
        original_subfolder="originals",
    )

    assert report.unlocked_count == 1
    entry = report.entries[0]
    archived = tmp_path / "originals" / "statement.pdf"
    assert Path(entry.output_path) == pdf_path
    assert Path(entry.original_moved_to) == archived
    assert not PdfReader(str(pdf_path)).is_encrypted
    assert PdfReader(str(archived)).is_encrypted


def test_unlock_renames_original_with_prefix_and_suffix(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "contract.pdf", password="Pass2")

    report = unlock_pdfs(
        target_path=str(pdf_path),
        passwords=["Pass2"],
        original_prefix="orig_",
        original_suffix="_locked",
    )

    assert report.unlocked_count == 1
    entry = report.entries[0]
    renamed_orig = tmp_path / "orig_contract_locked.pdf"
    assert Path(entry.output_path) == pdf_path
    assert Path(entry.original_moved_to) == renamed_orig
    assert not PdfReader(str(pdf_path)).is_encrypted
    assert PdfReader(str(renamed_orig)).is_encrypted


def test_unlock_replace_original_in_place(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "inplace.pdf", password="Pass3")

    report = unlock_pdfs(
        target_path=str(pdf_path),
        passwords=["Pass3"],
        replace_original=True,
    )

    assert report.unlocked_count == 1
    assert Path(report.entries[0].output_path) == pdf_path
    assert report.entries[0].original_moved_to is None
    assert not PdfReader(str(pdf_path)).is_encrypted


def test_unlock_same_folder_without_replace_adds_unlocked_suffix(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "safe.pdf", password="Pass4")

    report = unlock_pdfs(
        target_path=str(pdf_path),
        passwords=["Pass4"],
    )

    assert report.unlocked_count == 1
    expected = tmp_path / "safe_unlocked.pdf"
    assert Path(report.entries[0].output_path) == expected
    assert not PdfReader(str(expected)).is_encrypted
    assert PdfReader(str(pdf_path)).is_encrypted


def test_unlock_directory_recursive_pattern_collisions_and_skips_subfolders(tmp_path: Path):
    src = tmp_path / "archive"
    _make_pdf(src / "statement_jan.pdf", password="PassA")
    _make_pdf(src / "nested" / "statement_jan.pdf", password="PassB")
    _make_pdf(src / "nested" / "notes.pdf", password="PassA")
    _make_pdf(src / "statement_open.pdf", password=None)
    _make_pdf(src / "statement_unknown.pdf", password="Forgotten")

    out_dir = tmp_path / "out"
    pw_file = tmp_path / "pws.txt"
    pw_file.write_text("PassA\nPassB\n", encoding="utf-8")

    # Filter only files matching regex ^statement_
    report = unlock_pdfs(
        target_path=str(src),
        passwords_file=str(pw_file),
        output_dir=str(out_dir),
        recursive=True,
        pattern=r"^statement_",
        use_regex=True,
    )

    assert len(report.entries) == 4  # notes.pdf excluded by pattern
    assert report.unlocked_count == 2
    assert report.unencrypted_count == 1
    assert report.no_match_count == 1

    # Both colliding statement_jan.pdf outputs exist without overwriting each other
    outputs = sorted(p.name for p in out_dir.glob("*.pdf"))
    assert outputs == ["statement_jan.pdf", "statement_jan_1.pdf"]

    # Recursive run with output_subfolder/original_subfolder skips those subfolders on re-run
    report2 = unlock_pdfs(
        target_path=str(src),
        passwords_file=str(pw_file),
        output_subfolder="unlocked",
        original_subfolder="originals",
        recursive=True,
        pattern=r"^statement_",
        use_regex=True,
    )
    assert report2.unlocked_count == 2
    assert (src / "unlocked" / "statement_jan.pdf").exists()
    assert (src / "originals" / "statement_jan.pdf").exists()
    assert (src / "nested" / "unlocked" / "statement_jan.pdf").exists()
    assert (src / "nested" / "originals" / "statement_jan.pdf").exists()

    # Running a second time ignores the unlocked/ and originals/ subfolders
    report3 = unlock_pdfs(
        target_path=str(src),
        passwords_file=str(pw_file),
        output_subfolder="unlocked",
        original_subfolder="originals",
        recursive=True,
        pattern=r"^statement_",
        use_regex=True,
    )
    assert report3.unlocked_count == 0


def test_unlock_check_only_does_not_create_output(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "doc.pdf", password="MyOldPass")
    out_dir = tmp_path / "should_not_exist"

    report = unlock_pdfs(
        target_path=str(pdf_path),
        passwords=["MyOldPass"],
        output_dir=str(out_dir),
        check_only=True,
    )

    assert report.unlocked_count == 1
    assert report.entries[0].output_path is None
    assert not out_dir.exists()


def test_unlock_requires_at_least_one_password(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "doc.pdf", password="abc")
    with pytest.raises(ValueError, match="at least one candidate password"):
        unlock_pdfs(target_path=str(pdf_path), passwords=[])


def test_unused_passwords_shown_only_when_under_20(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "doc.pdf", password="MatchMe")

    # Under 20 candidates -> shows unused passwords
    report_small = unlock_pdfs(
        target_path=str(pdf_path),
        passwords=["UnusedA", "MatchMe", "UnusedB"],
        check_only=True,
    )
    assert report_small.unused_passwords == ["UnusedA", "UnusedB"]
    text_small = "\n".join(report_small.format_lines())
    assert "Passwords never matched (2/3): UnusedA, UnusedB" in text_small

    # 20+ candidates -> omits unused password list
    many = [f"pw{i}" for i in range(19)] + ["MatchMe"]
    report_large = unlock_pdfs(
        target_path=str(pdf_path),
        passwords=many,
        check_only=True,
    )
    text_large = "\n".join(report_large.format_lines())
    assert "Passwords never matched" not in text_large


def test_utf8_bom_and_trailing_space_password_handling(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "bom.pdf", password="FirstLinePass")
    pw_file = tmp_path / "pws_bom.txt"
    # UTF-8 BOM + trailing space on first line
    pw_file.write_bytes("\ufeffFirstLinePass   \nOtherPass\n".encode("utf-8"))

    report = unlock_pdfs(
        target_path=str(pdf_path),
        passwords_file=str(pw_file),
        check_only=True,
    )
    assert report.unlocked_count == 1
    assert report.entries[0].password == "FirstLinePass"


def test_phrase_builder_unlocks_with_remembered_fragments(tmp_path: Path):
    pdf_path = _make_pdf(tmp_path / "payslip.pdf", password="Worker-2022!")

    report = unlock_pdfs(
        target_path=str(pdf_path),
        phrase_tokens="worker, 2022, !",
        phrase_min_parts=2,
        phrase_max_parts=3,
        phrase_separators="-",
        phrase_title_case=True,
        output_subfolder="unlocked",
    )
    # Note: Worker-2022! mixes '-' and ''? Let's test exact separator join: Worker-2022-!
    assert report.unlocked_count == 0

    pdf_path2 = _make_pdf(tmp_path / "payslip2.pdf", password="Worker-2022-!")
    report2 = unlock_pdfs(
        target_path=str(pdf_path2),
        phrase_tokens="worker, 2022, !",
        phrase_min_parts=2,
        phrase_max_parts=3,
        phrase_separators="-",
        phrase_title_case=True,
        output_subfolder="unlocked",
    )
    assert report2.unlocked_count == 1
    assert report2.entries[0].password == "Worker-2022-!"
    assert not PdfReader(report2.entries[0].output_path).is_encrypted


def test_phrase_builder_enforces_hard_cap():
    candidates, truncated = PDFUnlocker.generate_phrase_candidates(
        tokens=["a", "b", "c", "d", "e", "f", "g", "h"],
        min_parts=1,
        max_parts=5,
        include_title_case=True,
        max_candidates=999999,  # exceeds hard cap of 2000
    )
    assert truncated is True
    assert len(candidates) == PDFUnlocker.MAX_PHRASE_CANDIDATES


def test_unlock_directory_does_not_skip_when_ancestor_matches_subfolder(tmp_path: Path):
    target = tmp_path / "unlocked" / "pdfs"
    _make_pdf(target / "doc.pdf", password="AncestorPass")

    report = unlock_pdfs(
        target_path=str(target),
        passwords=["AncestorPass"],
        output_subfolder="unlocked",
        recursive=True,
    )
    assert report.unlocked_count == 1
    assert (target / "unlocked" / "doc.pdf").exists()

    # Multi-segment output_subfolder skips exact relative path, not partial segment siblings
    multi = tmp_path / "multi"
    _make_pdf(multi / "out" / "keep.pdf", password="MultiPass")
    _make_pdf(multi / "out" / "unlocked" / "skip.pdf", password="MultiPass")
    report_multi = unlock_pdfs(
        target_path=str(multi),
        passwords=["MultiPass"],
        output_subfolder="out/unlocked",
        recursive=True,
        check_only=True,
    )
    assert [Path(e.source_path).name for e in report_multi.entries] == ["keep.pdf"]

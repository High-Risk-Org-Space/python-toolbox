"""Remove password protection from PDFs using a list of known candidate passwords.

Supports single PDF files or directories (with optional recursive scanning and
filename pattern filtering), saving unlocked copies with configurable output
directory/subfolder/prefix/suffix, optionally moving/renaming original locked
files to a subfolder or with a prefix/suffix, or replacing in-place. Also
includes a bounded phrase-combination helper (capped at 2,000 candidates) for
remembered password fragments.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from typing import Iterable, List, Optional

from core.pdf import PDFUnlockReport, PDFUnlocker


def _parse_separators(raw: Optional[Iterable[str] | str]) -> List[str]:
    seps: List[str] = [""]
    if not raw:
        return seps
    if isinstance(raw, str):
        # Accept space- or comma-separated tokens, e.g. "- _" or "-,_"
        for ch in raw.replace(",", " ").split():
            if ch not in seps:
                seps.append(ch)
    else:
        for item in raw:
            s = str(item)
            if s not in seps:
                seps.append(s)
    return seps


def unlock_pdfs(
    target_path: str,
    passwords_file: Optional[str] = None,
    passwords: Optional[Iterable[str]] = None,
    phrase_tokens: Optional[Iterable[str] | str] = None,
    phrase_min_parts: int = 1,
    phrase_max_parts: int = 3,
    phrase_separators: Optional[Iterable[str] | str] = None,
    phrase_title_case: bool = False,
    phrase_max_candidates: int = 1000,
    output_dir: Optional[str] = None,
    output_subfolder: str = "",
    output_prefix: str = "",
    output_suffix: str = "",
    original_subfolder: str = "",
    original_prefix: str = "",
    original_suffix: str = "",
    replace_original: bool = False,
    recursive: bool = False,
    pattern: str = "",
    use_regex: bool = False,
    check_only: bool = False,
    mask_passwords: bool = False,
) -> PDFUnlockReport:
    """Match and unlock (remove password protection from) PDF(s) at target_path."""
    candidates = PDFUnlocker.load_passwords(
        passwords_file=passwords_file or None,
        passwords=passwords,
    )

    truncated = False
    if phrase_tokens:
        generated, truncated = PDFUnlocker.generate_phrase_candidates(
            tokens=phrase_tokens,
            min_parts=phrase_min_parts,
            max_parts=phrase_max_parts,
            separators=_parse_separators(phrase_separators),
            include_title_case=phrase_title_case,
            max_candidates=phrase_max_candidates,
        )
        seen = set(candidates)
        for pw in generated:
            if pw not in seen:
                seen.add(pw)
                candidates.append(pw)

    if not candidates:
        raise ValueError(
            "Please provide at least one candidate password or phrase token."
        )

    report = PDFUnlocker.unlock_target(
        target_path=target_path,
        passwords=candidates,
        output_dir=output_dir or None,
        output_subfolder=output_subfolder,
        output_prefix=output_prefix,
        output_suffix=output_suffix,
        original_subfolder=original_subfolder,
        original_prefix=original_prefix,
        original_suffix=original_suffix,
        replace_original=replace_original,
        recursive=recursive,
        pattern=pattern,
        use_regex=use_regex,
        check_only=check_only,
    )
    report.candidates_truncated = truncated
    return report


def _cli() -> int:
    parser = argparse.ArgumentParser(
        description="Remove password protection from PDFs using known passwords or remembered phrase fragments."
    )
    parser.add_argument("target", help="PDF file or directory containing PDFs")
    parser.add_argument("-p", "--passwords-file", help="Text file with one password per line")
    parser.add_argument("-w", "--password", action="append", default=[], help="Candidate password (repeatable)")
    parser.add_argument("--prompt", action="store_true", help="Prompt interactively for passwords")
    parser.add_argument("--phrase-tokens", help="Comma-separated remembered fragments (e.g. 'worker,2022,!')")
    parser.add_argument("--phrase-min", type=int, default=1, help="Min fragments per combination (1-5)")
    parser.add_argument("--phrase-max", type=int, default=3, help="Max fragments per combination (1-5)")
    parser.add_argument("--phrase-sep", default="", help="Extra separators between fragments (e.g. '- _')")
    parser.add_argument("--phrase-title-case", action="store_true", help="Also try Title/lowercase variants of tokens")
    parser.add_argument("--phrase-max-candidates", type=int, default=1000, help="Max generated candidates (hard cap 2000)")
    parser.add_argument("-o", "--output-dir", help="Base directory to save unlocked PDFs (default: next to source)")
    parser.add_argument("--output-subfolder", default="", help="Subfolder for unlocked PDFs (e.g. unlocked)")
    parser.add_argument("--output-prefix", default="", help="Filename prefix for unlocked PDFs")
    parser.add_argument("--output-suffix", default="", help="Filename suffix for unlocked PDFs (before .pdf)")
    parser.add_argument("--original-subfolder", default="", help="Subfolder to move original locked PDFs into (e.g. originals)")
    parser.add_argument("--original-prefix", default="", help="Filename prefix for original locked PDFs")
    parser.add_argument("--original-suffix", default="", help="Filename suffix for original locked PDFs (before .pdf)")
    parser.add_argument("--replace-original", action="store_true", help="Replace original locked PDFs in-place")
    parser.add_argument("-r", "--recursive", action="store_true", help="Recurse into subdirectories")
    parser.add_argument("--pattern", default="", help="Optional filename filter pattern")
    parser.add_argument("--regex", action="store_true", help="Interpret --pattern as regex")
    parser.add_argument("--check-only", action="store_true", help="Only report matches; do not write/move files")
    parser.add_argument("--mask", action="store_true", help="Mask passwords in output")
    args = parser.parse_args()

    inline = list(args.password)
    if args.prompt or (not args.passwords_file and not inline and not args.phrase_tokens):
        print("Enter candidate passwords (one per line, empty line to finish):", file=sys.stderr)
        while True:
            try:
                pw = getpass.getpass("> ")
            except (EOFError, KeyboardInterrupt):
                break
            if not pw:
                break
            inline.append(pw)

    report = unlock_pdfs(
        target_path=args.target,
        passwords_file=args.passwords_file,
        passwords=inline,
        phrase_tokens=args.phrase_tokens,
        phrase_min_parts=args.phrase_min,
        phrase_max_parts=args.phrase_max,
        phrase_separators=args.phrase_sep,
        phrase_title_case=args.phrase_title_case,
        phrase_max_candidates=args.phrase_max_candidates,
        output_dir=args.output_dir,
        output_subfolder=args.output_subfolder,
        output_prefix=args.output_prefix,
        output_suffix=args.output_suffix,
        original_subfolder=args.original_subfolder,
        original_prefix=args.original_prefix,
        original_suffix=args.original_suffix,
        replace_original=args.replace_original,
        recursive=args.recursive,
        pattern=args.pattern,
        use_regex=args.regex,
        check_only=args.check_only,
        mask_passwords=args.mask,
    )
    for line in report.format_lines(mask_passwords=args.mask):
        print(line)
    return 0 if report.no_match_count == 0 and report.error_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(_cli())

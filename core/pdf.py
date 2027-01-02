"""Core PDF unlocking logic decoupled from the UI.

Provides reusable password-matching and decryption (password-removal) utilities
for single PDFs and batch directory runs, integrating with the toolbox's path
normalization, pattern matching, and batch processing frameworks.
"""

from __future__ import annotations

import itertools
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from core.filesystem import FileSystemManager
from core.patterns import (
    BatchStrategy,
    PatternContext,
    RegexMatchingStrategy,
    SimpleMatchingStrategy,
    run_batch_operation,
)
from utils.path_utils import normalize_path


@dataclass
class PDFUnlockEntry:
    """Result of attempting to unlock a single PDF file."""

    source_path: str
    status: str  # "unlocked" | "unencrypted" | "no_match" | "error"
    password: Optional[str] = None
    output_path: Optional[str] = None
    original_moved_to: Optional[str] = None
    error: Optional[str] = None


@dataclass
class PDFUnlockReport:
    """Aggregated report for a PDF unlocking run."""

    backend: str
    entries: List[PDFUnlockEntry] = field(default_factory=list)
    candidate_passwords: List[str] = field(default_factory=list)
    candidates_truncated: bool = False

    @property
    def unlocked_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "unlocked")

    @property
    def unencrypted_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "unencrypted")

    @property
    def no_match_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "no_match")

    @property
    def error_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "error")

    @property
    def unused_passwords(self) -> List[str]:
        """Candidate passwords that did not unlock any PDF in this run."""
        used = {
            e.password
            for e in self.entries
            if e.status == "unlocked" and e.password is not None
        }
        return [pw for pw in self.candidate_passwords if pw not in used]

    def format_lines(self, mask_passwords: bool = False) -> List[str]:
        """Format human-readable report lines suitable for GUI or CLI output."""
        lines = [
            f"Backend: {self.backend} | Files processed: {len(self.entries)}",
            "-" * 72,
        ]
        for entry in self.entries:
            if entry.status == "unencrypted":
                lines.append(f"[UNENCRYPTED] {entry.source_path}")
            elif entry.status == "unlocked":
                pw_display = (
                    PDFUnlocker.mask_password(entry.password or "")
                    if mask_passwords
                    else (entry.password or "<empty>")
                )
                dest = f" -> {entry.output_path}" if entry.output_path else ""
                orig = (
                    f" (original -> {entry.original_moved_to})"
                    if entry.original_moved_to
                    else ""
                )
                lines.append(
                    f"[UNLOCKED]    {entry.source_path} | password: {pw_display}{dest}{orig}"
                )
            elif entry.status == "no_match":
                lines.append(f"[NO MATCH]    {entry.source_path}")
            else:
                lines.append(f"[ERROR]       {entry.source_path} -> {entry.error}")
        lines.append("-" * 72)
        lines.append(
            f"Summary: unlocked={self.unlocked_count}, "
            f"unencrypted={self.unencrypted_count}, "
            f"no_match={self.no_match_count}, "
            f"errors={self.error_count}"
        )
        if self.candidates_truncated:
            lines.append(
                f"Note: Phrase generator reached its cap of {len(self.candidate_passwords)} candidates."
            )
        if 0 < len(self.candidate_passwords) < 20:
            unused = self.unused_passwords
            if unused:
                shown = [
                    PDFUnlocker.mask_password(pw) if mask_passwords else pw
                    for pw in unused
                ]
                lines.append(
                    f"Passwords never matched ({len(unused)}/{len(self.candidate_passwords)}): "
                    + ", ".join(shown)
                )
            else:
                lines.append(
                    f"All {len(self.candidate_passwords)} candidate password(s) matched at least one PDF."
                )
        return lines


class PDFUnlocker:
    """Centralized PDF password-matching and password-removal processor."""

    MAX_PHRASE_CANDIDATES = 2000
    MAX_PHRASE_PARTS = 5

    @staticmethod
    def parse_phrase_tokens(raw_tokens: Optional[Iterable[str] | str]) -> List[str]:
        """Parse comma- or newline-separated user-supplied phrase tokens."""
        if not raw_tokens:
            return []
        items: List[str] = []
        if isinstance(raw_tokens, str):
            chunks = [raw_tokens]
        else:
            chunks = [str(x) for x in raw_tokens]
        seen: set[str] = set()
        for chunk in chunks:
            for line in chunk.splitlines():
                for part in line.split(","):
                    token = part.strip()
                    if token and token not in seen:
                        seen.add(token)
                        items.append(token)
        return items

    @classmethod
    def generate_phrase_candidates(
        cls,
        tokens: Iterable[str] | str,
        min_parts: int = 1,
        max_parts: int = 3,
        separators: Iterable[str] = ("",),
        include_title_case: bool = False,
        max_candidates: int = 1000,
    ) -> Tuple[List[str], bool]:
        """Generate bounded combinations of user-supplied remembered password fragments.

        Strictly capped at MAX_PHRASE_CANDIDATES (2000) and 1..5 parts per combination.
        Returns (candidates, truncated).
        """
        parsed_tokens = cls.parse_phrase_tokens(tokens)
        if not parsed_tokens:
            return ([], False)

        cap = max(1, min(int(max_candidates), cls.MAX_PHRASE_CANDIDATES))
        lo = max(1, min(int(min_parts), cls.MAX_PHRASE_PARTS))
        hi = max(lo, min(int(max_parts), cls.MAX_PHRASE_PARTS, len(parsed_tokens)))

        sep_list: List[str] = []
        for s in separators:
            if s not in sep_list:
                sep_list.append(s)
        if not sep_list:
            sep_list = [""]

        # Build per-token case variants (original, plus optional Title case for alpha tokens)
        token_variants: List[List[str]] = []
        for tok in parsed_tokens:
            variants = [tok]
            if include_title_case:
                titled = tok[:1].upper() + tok[1:] if tok else tok
                if titled != tok:
                    variants.append(titled)
                lowered = tok.lower()
                if lowered not in variants:
                    variants.append(lowered)
            token_variants.append(variants)

        candidates: List[str] = []
        seen: set[str] = set()
        truncated = False

        for r in range(lo, hi + 1):
            for idx_combo in itertools.permutations(range(len(parsed_tokens)), r):
                variant_lists = [token_variants[i] for i in idx_combo]
                for chosen in itertools.product(*variant_lists):
                    active_seps = [""] if r == 1 else sep_list
                    for sep in active_seps:
                        pw = sep.join(chosen)
                        if pw not in seen:
                            if len(candidates) >= cap:
                                truncated = True
                                return (candidates, truncated)
                            seen.add(pw)
                            candidates.append(pw)

        return (candidates, truncated)

    @staticmethod
    def detect_backend() -> str:
        """Return the name of the first available PDF library, or empty string."""
        for module_name in ("pikepdf", "pypdf", "PyPDF2"):
            try:
                __import__(module_name)
                return module_name
            except ImportError:
                continue
        return ""

    @staticmethod
    def mask_password(password: str) -> str:
        """Mask a password for safe display in logs or UI."""
        if not password:
            return "<empty>"
        if len(password) <= 2:
            return "*" * len(password)
        return f"{password[0]}{'*' * (len(password) - 2)}{password[-1]}"

    @staticmethod
    def load_passwords(
        passwords_file: Optional[str] = None,
        passwords: Optional[Iterable[str]] = None,
    ) -> List[str]:
        """Collect deduplicated candidate passwords from a file and/or iterable."""
        candidates: List[str] = []
        seen: set[str] = set()

        def _add(pw: str) -> None:
            if pw and pw not in seen:
                seen.add(pw)
                candidates.append(pw)
            stripped = pw.strip()
            if stripped and stripped not in seen:
                seen.add(stripped)
                candidates.append(stripped)

        if passwords_file:
            norm_file = normalize_path(passwords_file)
            if not norm_file or not os.path.isfile(norm_file):
                raise FileNotFoundError(f"Passwords file not found: {passwords_file}")
            raw = Path(norm_file).read_text(encoding="utf-8-sig", errors="replace")
            for line in raw.splitlines():
                _add(line)

        if passwords:
            for item in passwords:
                # Allow multiline strings passed from GUI text boxes
                for line in str(item).splitlines():
                    _add(line)

        return candidates

    @staticmethod
    def _clean_subfolder(subfolder: str) -> str:
        cleaned = (subfolder or "").strip().strip("/\\")
        if cleaned in ("", "."):
            return ""
        # Prevent path traversal outside base directory
        parts = [p for p in Path(cleaned).parts if p not in ("", ".", "..")]
        return os.path.join(*parts) if parts else ""

    @staticmethod
    def _is_in_skip_subfolders(
        file_path: str,
        root_dir: Optional[Path],
        skip_subfolders: Tuple[Tuple[str, ...], ...],
    ) -> bool:
        """Return True if file_path sits inside any configured relative subfolder."""
        if not skip_subfolders:
            return False
        parent = Path(file_path).resolve().parent
        if root_dir is not None:
            try:
                rel_parts = parent.relative_to(root_dir).parts
            except ValueError:
                return False
        else:
            rel_parts = parent.parts
        for skip_parts in skip_subfolders:
            n = len(skip_parts)
            if n and any(
                rel_parts[i : i + n] == skip_parts
                for i in range(len(rel_parts) - n + 1)
            ):
                return True
        return False

    @staticmethod
    def _dedupe_path(candidate: Path, allow_same_as: Optional[Path] = None) -> Path:
        """Avoid overwriting an existing file unless it matches allow_same_as."""
        if not candidate.exists():
            return candidate
        if allow_same_as is not None and candidate.resolve() == allow_same_as.resolve():
            return candidate
        idx = 1
        stem, suffix = candidate.stem, candidate.suffix
        while True:
            alt = candidate.parent / f"{stem}_{idx}{suffix}"
            if not alt.exists():
                return alt
            idx += 1

    @classmethod
    def resolve_original_path(
        cls,
        source_path: str,
        original_subfolder: str = "",
        original_prefix: str = "",
        original_suffix: str = "",
    ) -> Optional[str]:
        """Compute destination path for moving/renaming the original locked PDF, if configured."""
        sub = cls._clean_subfolder(original_subfolder)
        prefix = original_prefix or ""
        suffix = original_suffix or ""
        if not sub and not prefix and not suffix:
            return None

        src = Path(source_path)
        dest_dir = src.parent / sub if sub else src.parent
        FileSystemManager.ensure_dir(str(dest_dir))
        new_name = f"{prefix}{src.stem}{suffix}{src.suffix}"
        candidate = cls._dedupe_path(dest_dir / new_name)
        return str(candidate)

    @classmethod
    def resolve_output_path(
        cls,
        source_path: str,
        output_dir: Optional[str] = None,
        output_subfolder: str = "",
        output_prefix: str = "",
        output_suffix: str = "",
        allow_same_as_source: bool = False,
    ) -> str:
        """Compute destination path for the unlocked (password-removed) PDF."""
        src = Path(source_path)
        base_dir = Path(normalize_path(output_dir)) if output_dir else src.parent
        sub = cls._clean_subfolder(output_subfolder)
        dest_dir = base_dir / sub if sub else base_dir
        FileSystemManager.ensure_dir(str(dest_dir))

        prefix = output_prefix or ""
        suffix = output_suffix or ""
        new_name = f"{prefix}{src.stem}{suffix}{src.suffix}"
        candidate = dest_dir / new_name

        # If writing to the exact same path as source without replacing or relocating original,
        # append "_unlocked" so we never silently clobber the locked original.
        if (
            not allow_same_as_source
            and candidate.exists()
            and candidate.resolve() == src.resolve()
        ):
            candidate = dest_dir / f"{src.stem}_unlocked{src.suffix}"

        final_path = cls._dedupe_path(
            candidate, allow_same_as=src if allow_same_as_source else None
        )
        return str(final_path)

    @staticmethod
    def _verify_unencrypted(pdf_path: str, backend: str) -> None:
        """Verify that the written output PDF opens cleanly without a password."""
        if backend == "pikepdf":
            import pikepdf

            with pikepdf.open(pdf_path) as pdf:
                if pdf.is_encrypted:
                    raise RuntimeError("Output PDF is still encrypted after save.")
        else:
            mod = __import__(backend)
            reader = mod.PdfReader(pdf_path)
            if reader.is_encrypted:
                raise RuntimeError("Output PDF is still encrypted after save.")

    @classmethod
    def unlock_file(
        cls,
        pdf_path: str,
        passwords: List[str],
        output_dir: Optional[str] = None,
        output_subfolder: str = "",
        output_prefix: str = "",
        output_suffix: str = "",
        original_subfolder: str = "",
        original_prefix: str = "",
        original_suffix: str = "",
        replace_original: bool = False,
        check_only: bool = False,
        backend: Optional[str] = None,
    ) -> PDFUnlockEntry:
        """Attempt to unlock a single PDF and write an unencrypted copy."""
        norm_pdf = normalize_path(pdf_path)
        if not norm_pdf or not os.path.isfile(norm_pdf):
            return PDFUnlockEntry(
                source_path=str(pdf_path),
                status="error",
                error=f"File not found: {pdf_path}",
            )

        active_backend = backend or cls.detect_backend()
        if not active_backend:
            raise RuntimeError(
                "No PDF library installed. Install 'pypdf' + 'cryptography' or 'pikepdf'."
            )

        temp_out: Optional[str] = None
        original_dest: Optional[str] = None
        final_out: Optional[str] = None

        try:
            will_relocate_original = bool(
                cls._clean_subfolder(original_subfolder)
                or original_prefix
                or original_suffix
            )
            allow_same_as_source = replace_original or will_relocate_original

            if not check_only:
                final_out = cls.resolve_output_path(
                    norm_pdf,
                    output_dir=output_dir,
                    output_subfolder=output_subfolder,
                    output_prefix=output_prefix,
                    output_suffix=output_suffix,
                    allow_same_as_source=allow_same_as_source,
                )
                # Write to a temp file in the destination directory first so originals
                # are never touched unless decryption + verification succeed.
                dest_parent = str(Path(final_out).parent)
                fd, temp_out = tempfile.mkstemp(
                    prefix=".pdf_unlock_", suffix=".tmp.pdf", dir=dest_parent
                )
                os.close(fd)

            if active_backend == "pikepdf":
                status, matched = cls._unlock_with_pikepdf(norm_pdf, passwords, temp_out)
            else:
                status, matched = cls._unlock_with_pypdf(
                    norm_pdf, passwords, temp_out, active_backend
                )

            if status != "unlocked" or check_only:
                if temp_out and os.path.exists(temp_out):
                    os.unlink(temp_out)
                return PDFUnlockEntry(
                    source_path=norm_pdf,
                    status=status,
                    password=matched,
                )

            assert temp_out is not None and final_out is not None
            cls._verify_unencrypted(temp_out, active_backend)

            if will_relocate_original:
                original_dest = cls.resolve_original_path(
                    norm_pdf,
                    original_subfolder=original_subfolder,
                    original_prefix=original_prefix,
                    original_suffix=original_suffix,
                )
                if original_dest:
                    shutil.move(norm_pdf, original_dest)

            os.replace(temp_out, final_out)
            temp_out = None

            return PDFUnlockEntry(
                source_path=norm_pdf,
                status="unlocked",
                password=matched,
                output_path=final_out,
                original_moved_to=original_dest,
            )
        except Exception as exc:
            if temp_out and os.path.exists(temp_out):
                try:
                    os.unlink(temp_out)
                except OSError:
                    pass
            logging.error("Error unlocking PDF %s: %s", norm_pdf, exc)
            return PDFUnlockEntry(source_path=norm_pdf, status="error", error=str(exc))

    @staticmethod
    def _unlock_with_pikepdf(
        pdf_path: str, passwords: List[str], out_path: Optional[str]
    ) -> Tuple[str, Optional[str]]:
        import pikepdf

        try:
            with pikepdf.open(pdf_path) as pdf:
                if not pdf.is_encrypted:
                    return ("unencrypted", None)
                if out_path is not None:
                    pdf.save(out_path)
                return ("unlocked", "")
        except pikepdf.PasswordError:
            pass

        for pw in passwords:
            try:
                with pikepdf.open(pdf_path, password=pw) as pdf:
                    if out_path is not None:
                        pdf.save(out_path)
                    return ("unlocked", pw)
            except pikepdf.PasswordError:
                continue

        return ("no_match", None)

    @staticmethod
    def _unlock_with_pypdf(
        pdf_path: str,
        passwords: List[str],
        out_path: Optional[str],
        module_name: str,
    ) -> Tuple[str, Optional[str]]:
        mod = __import__(module_name)
        reader = mod.PdfReader(pdf_path)

        if not reader.is_encrypted:
            return ("unencrypted", None)

        for pw in ["", *passwords]:
            try:
                result = reader.decrypt(pw)
            except Exception as exc:
                raise RuntimeError(
                    f"{module_name} could not decrypt {os.path.basename(pdf_path)} ({exc}). "
                    "For AES-256 PDFs, install 'cryptography' or 'pikepdf'."
                ) from exc

            if result:
                if out_path is not None:
                    writer = mod.PdfWriter()
                    for page in reader.pages:
                        writer.add_page(page)
                    if reader.metadata:
                        writer.add_metadata(reader.metadata)
                    with open(out_path, "wb") as f:
                        writer.write(f)
                return ("unlocked", pw)

        return ("no_match", None)

    @classmethod
    def unlock_target(
        cls,
        target_path: str,
        passwords: List[str],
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
        backend: Optional[str] = None,
    ) -> PDFUnlockReport:
        """Unlock a single PDF file or all matching PDFs in a directory."""
        norm_target = normalize_path(target_path)
        if not norm_target or not os.path.exists(norm_target):
            raise FileNotFoundError(f"Target path not found: {target_path}")

        active_backend = backend or cls.detect_backend()
        if not active_backend:
            raise RuntimeError(
                "No PDF library installed. Install 'pypdf' + 'cryptography' or 'pikepdf'."
            )

        if os.path.isfile(norm_target):
            entry = cls.unlock_file(
                norm_target,
                passwords=passwords,
                output_dir=output_dir,
                output_subfolder=output_subfolder,
                output_prefix=output_prefix,
                output_suffix=output_suffix,
                original_subfolder=original_subfolder,
                original_prefix=original_prefix,
                original_suffix=original_suffix,
                replace_original=replace_original,
                check_only=check_only,
                backend=active_backend,
            )
            return PDFUnlockReport(
                backend=active_backend,
                entries=[entry],
                candidate_passwords=list(passwords),
            )

        strategy = PDFUnlockBatchStrategy(
            passwords=passwords,
            output_dir=output_dir,
            output_subfolder=output_subfolder,
            output_prefix=output_prefix,
            output_suffix=output_suffix,
            original_subfolder=original_subfolder,
            original_prefix=original_prefix,
            original_suffix=original_suffix,
            replace_original=replace_original,
            pattern=pattern,
            use_regex=use_regex,
            check_only=check_only,
            backend=active_backend,
            root_dir=norm_target,
        )
        run_batch_operation(norm_target, strategy, recursive=recursive)
        return PDFUnlockReport(
            backend=active_backend,
            entries=strategy.entries,
            candidate_passwords=list(passwords),
        )


class PDFUnlockBatchStrategy(BatchStrategy):
    """Batch strategy for matching and unlocking PDFs in a directory."""

    def __init__(
        self,
        passwords: List[str],
        output_dir: Optional[str] = None,
        output_subfolder: str = "",
        output_prefix: str = "",
        output_suffix: str = "",
        original_subfolder: str = "",
        original_prefix: str = "",
        original_suffix: str = "",
        replace_original: bool = False,
        pattern: str = "",
        use_regex: bool = False,
        check_only: bool = False,
        backend: Optional[str] = None,
        root_dir: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.passwords = passwords
        self.output_dir = output_dir
        self.output_subfolder = output_subfolder
        self.output_prefix = output_prefix
        self.output_suffix = output_suffix
        self.original_subfolder = original_subfolder
        self.original_prefix = original_prefix
        self.original_suffix = original_suffix
        self.replace_original = replace_original
        self.pattern = pattern.strip() if pattern else ""
        self.check_only = check_only
        self.backend = backend or PDFUnlocker.detect_backend()
        self.matcher: Optional[PatternContext] = None
        if self.pattern:
            matching_strategy = (
                RegexMatchingStrategy() if use_regex else SimpleMatchingStrategy()
            )
            self.matcher = PatternContext(matching_strategy)

        # Skip any files already inside configured output/original subfolders
        # relative to root_dir so ancestor names matching a subfolder do not
        # hide the target directory itself.
        self._root_dir = Path(normalize_path(root_dir)).resolve() if root_dir else None
        self._skip_subfolders = tuple(
            Path(sub).parts
            for sub in (
                PDFUnlocker._clean_subfolder(output_subfolder),
                PDFUnlocker._clean_subfolder(original_subfolder),
            )
            if sub
        )
        self._created_paths: set[str] = set()
        self.entries: List[PDFUnlockEntry] = []

    def get_extensions(self) -> Optional[Iterable[str]]:
        return [".pdf"]

    def filter(self, file_path: str) -> bool:
        norm = normalize_path(file_path)
        if norm in self._created_paths:
            return False
        if PDFUnlocker._is_in_skip_subfolders(norm, self._root_dir, self._skip_subfolders):
            return False
        if self.matcher is None:
            return True
        return self.matcher.match(os.path.basename(file_path), self.pattern)

    def execute(self, file_path: str) -> Optional[str]:
        entry = PDFUnlocker.unlock_file(
            file_path,
            passwords=self.passwords,
            output_dir=self.output_dir,
            output_subfolder=self.output_subfolder,
            output_prefix=self.output_prefix,
            output_suffix=self.output_suffix,
            original_subfolder=self.original_subfolder,
            original_prefix=self.original_prefix,
            original_suffix=self.original_suffix,
            replace_original=self.replace_original,
            check_only=self.check_only,
            backend=self.backend,
        )
        if entry.output_path:
            self._created_paths.add(normalize_path(entry.output_path))
        if entry.original_moved_to:
            self._created_paths.add(normalize_path(entry.original_moved_to))
        self.entries.append(entry)
        if entry.status == "unlocked":
            return entry.output_path or entry.source_path
        return None

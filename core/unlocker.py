"""Multi-format file unlocker core decoupled from the UI.

Supports matching candidate passwords and removing password protection across
common formats:
  - PDF (.pdf) via pikepdf / pypdf / PyPDF2
  - Microsoft Office (.docx, .xlsx, .pptx, .doc, .xls, .ppt) via msoffcrypto-tool
  - ZIP archives (.zip, incl. AES-256 & ZipCrypto) via pyzipper / zipfile
  - 7-Zip archives (.7z) via py7zr
  - RAR archives (.rar) via rarfile or unrar/7z/unar CLI
  - PKCS#12 / PFX keystores (.p12, .pfx) via cryptography
  - Encrypted PEM private keys (.pem, .key) via cryptography

Supports:
  - Removing password protection (saving unencrypted files or re-packed archives)
  - Extracting archives directly on decrypt (with path-traversal protection)
  - Check-only / print-matched-password mode (no files written or moved)
  - Output/original subfolder, prefix, suffix, and atomic in-place replacement
  - Bounded phrase-fragment candidate generation (hard-capped at 2,000)
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import tempfile
import zipfile
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from core.filesystem import FileSystemManager
from core.patterns import (
    BatchStrategy,
    PatternContext,
    RegexMatchingStrategy,
    SimpleMatchingStrategy,
    run_batch_operation,
)
from core.pdf import PDFUnlocker
from utils.path_utils import normalize_path


FORMAT_GROUPS: Dict[str, Tuple[str, ...]] = {
    "all": (".pdf", ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".zip", ".7z", ".rar", ".p12", ".pfx", ".pem", ".key"),
    "pdf": (".pdf",),
    "office": (".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt"),
    "zip": (".zip",),
    "7z": (".7z",),
    "rar": (".rar",),
    "archives": (".zip", ".7z", ".rar"),
    "certs": (".p12", ".pfx", ".pem", ".key"),
}

ARCHIVE_EXTENSIONS = frozenset({".zip", ".7z", ".rar"})


@dataclass
class FileUnlockEntry:
    """Result of attempting to unlock a single file."""

    source_path: str
    file_format: str  # "pdf" | "office" | "zip" | "7z" | "unknown"
    status: str       # "unlocked" | "unencrypted" | "no_match" | "error"
    password: Optional[str] = None
    output_path: Optional[str] = None
    original_moved_to: Optional[str] = None
    extracted: bool = False
    error: Optional[str] = None


@dataclass
class FileUnlockReport:
    """Aggregated report for a multi-format file unlocking run."""

    entries: List[FileUnlockEntry] = field(default_factory=list)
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
        used = {
            e.password
            for e in self.entries
            if e.status == "unlocked" and e.password is not None
        }
        return [pw for pw in self.candidate_passwords if pw not in used]

    def format_lines(self, mask_passwords: bool = False) -> List[str]:
        lines = [
            f"Files processed: {len(self.entries)} | Candidate passwords: {len(self.candidate_passwords)}",
            "-" * 72,
        ]
        for entry in self.entries:
            fmt = entry.file_format.upper()
            if entry.status == "unencrypted":
                lines.append(f"[UNENCRYPTED:{fmt}] {entry.source_path}")
            elif entry.status == "unlocked":
                pw_display = (
                    PDFUnlocker.mask_password(entry.password or "")
                    if mask_passwords
                    else (entry.password or "<empty>")
                )
                if entry.output_path:
                    verb = "extracted ->" if entry.extracted else "->"
                    dest = f" {verb} {entry.output_path}"
                else:
                    dest = ""
                orig = (
                    f" (original -> {entry.original_moved_to})"
                    if entry.original_moved_to
                    else ""
                )
                lines.append(
                    f"[UNLOCKED:{fmt}]    {entry.source_path} | password: {pw_display}{dest}{orig}"
                )
            elif entry.status == "no_match":
                lines.append(f"[NO MATCH:{fmt}]    {entry.source_path}")
            else:
                lines.append(f"[ERROR:{fmt}]       {entry.source_path} -> {entry.error}")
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
                    f"All {len(self.candidate_passwords)} candidate password(s) matched at least one file."
                )
        return lines


def _safe_extract_path(base_dir: Path, member_name: str) -> Path:
    """Resolve an archive member path safely inside base_dir (blocks Zip-Slip)."""
    if "\x00" in member_name:
        raise ValueError(f"Blocked unsafe archive path containing null byte: {member_name!r}")
    if re.match(r"^[A-Za-z]:", member_name) or member_name.startswith("\\"):
        raise ValueError(f"Blocked unsafe archive path traversal: {member_name}")
    normalized = member_name.replace("\\", "/")
    base_resolved = base_dir.resolve()
    target = (base_resolved / normalized).resolve()
    if target != base_resolved and base_resolved not in target.parents:
        raise ValueError(f"Blocked unsafe archive path traversal: {member_name}")
    return target


class FormatUnlockHandler(ABC):
    """Strategy interface for unlocking a specific file format."""

    format_name: str = "unknown"
    extensions: Tuple[str, ...] = ()
    is_archive: bool = False

    @abstractmethod
    def process(
        self,
        source_path: str,
        passwords: List[str],
        temp_output: Optional[str],
        extract_dir: Optional[str],
        check_only: bool,
    ) -> Tuple[str, Optional[str]]:
        """Attempt to unlock source_path.

        Returns (status, matched_password) where status is one of:
        "unlocked", "unencrypted", "no_match".
        """


class PDFFormatHandler(FormatUnlockHandler):
    format_name = "pdf"
    extensions = (".pdf",)
    is_archive = False

    def process(
        self,
        source_path: str,
        passwords: List[str],
        temp_output: Optional[str],
        extract_dir: Optional[str],
        check_only: bool,
    ) -> Tuple[str, Optional[str]]:
        backend = PDFUnlocker.detect_backend()
        if not backend:
            raise RuntimeError(
                "No PDF library installed. Install 'pypdf' + 'cryptography' or 'pikepdf'."
            )
        out_path = None if check_only else temp_output
        if backend == "pikepdf":
            status, matched = PDFUnlocker._unlock_with_pikepdf(
                source_path, passwords, out_path
            )
        else:
            status, matched = PDFUnlocker._unlock_with_pypdf(
                source_path, passwords, out_path, backend
            )
        if status == "unlocked" and out_path:
            PDFUnlocker._verify_unencrypted(out_path, backend)
        return (status, matched)


class OfficeFormatHandler(FormatUnlockHandler):
    format_name = "office"
    extensions = (".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt")
    is_archive = False

    def process(
        self,
        source_path: str,
        passwords: List[str],
        temp_output: Optional[str],
        extract_dir: Optional[str],
        check_only: bool,
    ) -> Tuple[str, Optional[str]]:
        try:
            import msoffcrypto
        except ImportError as exc:
            raise RuntimeError(
                "Office unlocking requires 'msoffcrypto-tool'. Run: uv sync"
            ) from exc

        with open(source_path, "rb") as f:
            office_file = msoffcrypto.OfficeFile(f)
            if not office_file.is_encrypted():
                return ("unencrypted", None)

            for pw in passwords:
                try:
                    f.seek(0)
                    office_file = msoffcrypto.OfficeFile(f)
                    office_file.load_key(password=pw, verify_password=True)
                    if check_only:
                        # Verify decryption actually succeeds in memory
                        import io
                        office_file.decrypt(io.BytesIO())
                    elif temp_output:
                        with open(temp_output, "wb") as out_f:
                            office_file.decrypt(out_f)
                    return ("unlocked", pw)
                except Exception:
                    continue

        return ("no_match", None)


class ZipFormatHandler(FormatUnlockHandler):
    format_name = "zip"
    extensions = (".zip",)
    is_archive = True

    @staticmethod
    def _open_zip(path: str):
        try:
            import pyzipper
            return pyzipper.AESZipFile(path, "r")
        except ImportError:
            return zipfile.ZipFile(path, "r")

    def process(
        self,
        source_path: str,
        passwords: List[str],
        temp_output: Optional[str],
        extract_dir: Optional[str],
        check_only: bool,
    ) -> Tuple[str, Optional[str]]:
        with self._open_zip(source_path) as zf:
            infos = zf.infolist()
            encrypted_infos = [info for info in infos if info.flag_bits & 0x1]
            if not encrypted_infos:
                return ("unencrypted", None)

            probe = next(
                (info for info in encrypted_infos if not info.is_dir()),
                encrypted_infos[0],
            )

            matched_pw: Optional[str] = None
            for pw in passwords:
                try:
                    pw_bytes = pw.encode("utf-8")
                    with zf.open(probe, "r", pwd=pw_bytes) as member_f:
                        member_f.read(64)
                    matched_pw = pw
                    break
                except (RuntimeError, zipfile.BadZipFile, Exception):
                    continue

            if matched_pw is None:
                return ("no_match", None)

            if check_only:
                return ("unlocked", matched_pw)

            pw_bytes = matched_pw.encode("utf-8")
            if extract_dir:
                dest_base = Path(extract_dir)
                dest_base.mkdir(parents=True, exist_ok=True)
                for info in infos:
                    target = _safe_extract_path(dest_base, info.filename)
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(info, "r", pwd=pw_bytes) as src_f, open(target, "wb") as dst_f:
                            shutil.copyfileobj(src_f, dst_f)
            elif temp_output:
                # Re-pack into a clean, unencrypted standard ZIP
                with zipfile.ZipFile(
                    temp_output, "w", compression=zipfile.ZIP_DEFLATED
                ) as out_zf:
                    for info in infos:
                        if info.is_dir():
                            out_zf.writestr(info.filename, b"")
                        else:
                            with zf.open(info, "r", pwd=pw_bytes) as src_f:
                                out_zf.writestr(info.filename, src_f.read())

            return ("unlocked", matched_pw)


class SevenZipFormatHandler(FormatUnlockHandler):
    format_name = "7z"
    extensions = (".7z",)
    is_archive = True

    def process(
        self,
        source_path: str,
        passwords: List[str],
        temp_output: Optional[str],
        extract_dir: Optional[str],
        check_only: bool,
    ) -> Tuple[str, Optional[str]]:
        try:
            import py7zr
        except ImportError as exc:
            raise RuntimeError(
                "7z unlocking requires 'py7zr'. Run: uv sync"
            ) from exc

        # First check whether it opens without encryption
        try:
            with py7zr.SevenZipFile(source_path, mode="r") as archive:
                if not archive.needs_password():
                    return ("unencrypted", None)
        except Exception:
            pass  # Header-encrypted 7z archives raise until the right password is supplied

        matched_pw: Optional[str] = None
        for pw in passwords:
            try:
                with py7zr.SevenZipFile(source_path, mode="r", password=pw) as archive:
                    if archive.testzip() is None:
                        matched_pw = pw
                        break
            except Exception:
                continue

        if matched_pw is None:
            return ("no_match", None)

        if check_only:
            return ("unlocked", matched_pw)

        with py7zr.SevenZipFile(source_path, mode="r", password=matched_pw) as archive:
            names = archive.getnames()
            if extract_dir:
                dest_base = Path(extract_dir)
                dest_base.mkdir(parents=True, exist_ok=True)
                for name in names:
                    _safe_extract_path(dest_base, name)
                archive.extractall(path=str(dest_base))
            elif temp_output:
                # Extract to temp staging dir and re-pack as an unencrypted .7z
                with tempfile.TemporaryDirectory(prefix="py7z_repack_") as stage:
                    stage_path = Path(stage)
                    for name in names:
                        _safe_extract_path(stage_path, name)
                    archive.extractall(path=stage)
                    with py7zr.SevenZipFile(temp_output, mode="w") as out_archive:
                        for item in sorted(stage_path.rglob("*")):
                            rel = item.relative_to(stage_path)
                            if item.is_file():
                                out_archive.write(str(item), arcname=str(rel))

        return ("unlocked", matched_pw)


class RarFormatHandler(FormatUnlockHandler):
    """Handler for .rar archives via rarfile or system 7z/unrar/unar CLI."""

    format_name = "rar"
    extensions = (".rar",)
    is_archive = True
    _CLI_TIMEOUT_SECONDS = 120

    @staticmethod
    def _find_cli() -> Optional[Tuple[str, str]]:
        for tool in ("unrar", "7z", "7zz", "unar"):
            exe = shutil.which(tool)
            if exe:
                return (tool, exe)
        return None

    @staticmethod
    def _find_lsar(unar_exe: str) -> Optional[str]:
        sibling = Path(unar_exe).with_name("lsar")
        if sibling.is_file() and os.access(sibling, os.X_OK):
            return str(sibling)
        return shutil.which("lsar")

    @staticmethod
    def _is_unsafe_unix_mode(token: str) -> bool:
        return bool(re.match(r"^[lbcps][rwxstST-]{9}$", token))

    @classmethod
    def _parse_unrar_listing(cls, output: str) -> List[str]:
        """Parse `unrar lt` technical output and reject symlink/special entries."""
        members: List[str] = []
        current_name: Optional[str] = None
        current_type: Optional[str] = None
        current_target: Optional[str] = None
        current_attrs: Optional[str] = None

        def _flush_entry() -> None:
            if current_name is None:
                return
            entry_type = (current_type or "").strip().lower()
            if entry_type and entry_type not in {"file", "directory"}:
                raise ValueError(
                    f"Blocked unsafe RAR archive entry '{current_name}' (type: {current_type})"
                )
            if current_target:
                raise ValueError(
                    f"Blocked unsafe RAR link entry '{current_name}' -> {current_target}"
                )
            if current_attrs:
                attrs = current_attrs.strip()
                for token in attrs.split():
                    if cls._is_unsafe_unix_mode(token):
                        raise ValueError(
                            f"Blocked unsafe RAR archive entry '{current_name}' (mode: {token})"
                        )
            members.append(current_name)

        for raw_line in output.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            name_match = re.match(r"^Name:\s*(.*)$", line)
            if name_match:
                _flush_entry()
                current_name = name_match.group(1)
                current_type = None
                current_target = None
                current_attrs = None
                continue
            if current_name is None:
                continue
            type_match = re.match(r"^Type:\s*(.*)$", line)
            if type_match:
                current_type = type_match.group(1)
                continue
            target_match = re.match(r"^Target:\s*(.*)$", line)
            if target_match:
                current_target = target_match.group(1).strip()
                continue
            attrs_match = re.match(r"^Attributes:\s*(.*)$", line)
            if attrs_match:
                current_attrs = attrs_match.group(1)
                continue

        _flush_entry()
        if not members:
            raise RuntimeError("Failed to parse any archive members from unrar listing output.")
        return members

    @classmethod
    def _parse_7z_listing(cls, output: str) -> List[str]:
        """Parse `7z l -slt` / `7zz l -slt` output and reject symlink/special entries."""
        lines = output.splitlines()
        sep_idx: Optional[int] = None
        for idx, line in enumerate(lines):
            if line.strip() == "----------":
                sep_idx = idx
                break
        if sep_idx is None:
            raise RuntimeError("Failed to parse 7z technical listing output (missing separator).")

        members: List[str] = []
        blocks: List[List[str]] = []
        current_block: List[str] = []
        for raw_line in lines[sep_idx + 1 :]:
            if not raw_line.strip():
                if current_block:
                    blocks.append(current_block)
                    current_block = []
                continue
            current_block.append(raw_line)
        if current_block:
            blocks.append(current_block)

        for block in blocks:
            kv: Dict[str, str] = {}
            for raw_line in block:
                if "=" not in raw_line:
                    continue
                key, value = raw_line.split("=", 1)
                kv[key.strip()] = value.strip()
            path = kv.get("Path")
            if not path:
                continue
            for link_key in ("Symbolic Link", "Hard Link", "Link", "Target"):
                if kv.get(link_key):
                    raise ValueError(
                        f"Blocked unsafe RAR link entry '{path}' ({link_key}: {kv[link_key]})"
                    )
            mode = kv.get("Mode", "")
            if mode and cls._is_unsafe_unix_mode(mode.split()[0]):
                raise ValueError(
                    f"Blocked unsafe RAR archive entry '{path}' (mode: {mode})"
                )
            attrs = kv.get("Attributes", "")
            if attrs:
                for token in attrs.split():
                    if cls._is_unsafe_unix_mode(token) or token == "l":
                        raise ValueError(
                            f"Blocked unsafe RAR archive entry '{path}' (attributes: {attrs})"
                        )
            characteristics = kv.get("Characteristics", "").upper()
            if any(flag in characteristics for flag in ("SYMLINK", "HARDLINK", "REPARSE")):
                raise ValueError(
                    f"Blocked unsafe RAR archive entry '{path}' (characteristics: {kv['Characteristics']})"
                )
            members.append(path)

        if not members:
            raise RuntimeError("Failed to parse any archive members from 7z listing output.")
        return members

    @staticmethod
    def _parse_lsar_listing(output: str) -> List[str]:
        """Parse `lsar -j` JSON output and reject symlink/special entries."""
        try:
            payload = json.loads(output)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Failed to parse lsar JSON listing output: {exc}") from exc

        contents = payload.get("lsarContents") if isinstance(payload, dict) else None
        if not isinstance(contents, list) or not contents:
            raise RuntimeError("Failed to parse any archive members from lsar JSON listing output.")

        members: List[str] = []
        for entry in contents:
            if not isinstance(entry, dict):
                raise RuntimeError("Unexpected entry format in lsar JSON listing output.")
            name = entry.get("XADFileName")
            if not isinstance(name, str) or not name:
                raise RuntimeError("Missing member filename in lsar JSON listing output.")
            if entry.get("XADIsLink") or entry.get("XADLinkDestination"):
                raise ValueError(f"Blocked unsafe RAR link entry '{name}'")
            posix_perms = entry.get("XADPosixPermissions")
            if isinstance(posix_perms, int):
                file_type = stat.S_IFMT(posix_perms)
                if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ValueError(
                        f"Blocked unsafe RAR archive entry '{name}' (mode: {oct(posix_perms)})"
                    )
            members.append(name)
        return members

    @staticmethod
    def _reject_extracted_symlinks(extract_dir: Path) -> None:
        for root, dirs, files in os.walk(extract_dir, followlinks=False):
            for name in dirs + files:
                candidate = Path(root) / name
                if candidate.is_symlink():
                    try:
                        candidate.unlink()
                    except OSError:
                        pass
                    raise ValueError(f"Blocked extracted symlink: {candidate}")

    def process(
        self,
        source_path: str,
        passwords: List[str],
        temp_output: Optional[str] = None,
        extract_dir: Optional[str] = None,
        check_only: bool = False,
    ) -> Tuple[str, Optional[str]]:
        import subprocess

        try:
            import rarfile  # type: ignore
        except ImportError:
            rarfile = None

        if rarfile is not None:
            with rarfile.RarFile(source_path) as rf:
                needs_pw = rf.needs_password()
                if not needs_pw:
                    if not check_only and extract_dir:
                        dest_base = Path(extract_dir)
                        dest_base.mkdir(parents=True, exist_ok=True)
                        for info in rf.infolist():
                            _safe_extract_path(dest_base, info.filename)
                        rf.extractall(path=str(dest_base))
                    return ("unencrypted", None)

                matched_pw: Optional[str] = None
                for pw in passwords:
                    try:
                        rf.setpassword(pw)
                        rf.testrar()
                        matched_pw = pw
                        break
                    except Exception:
                        continue

                if matched_pw is None:
                    return ("no_match", None)
                if check_only:
                    return ("unlocked", matched_pw)
                if not extract_dir:
                    raise RuntimeError(
                        "RAR files cannot be re-packed without encryption; enable 'Extract archives on decrypt' or 'Check password only'."
                    )
                dest_base = Path(extract_dir)
                dest_base.mkdir(parents=True, exist_ok=True)
                for info in rf.infolist():
                    _safe_extract_path(dest_base, info.filename)
                rf.extractall(path=str(dest_base), pwd=matched_pw)
                return ("unlocked", matched_pw)

        cli = self._find_cli()
        if not cli:
            raise RuntimeError(
                "RAR support requires the 'rarfile' package or an 'unrar', '7z', or 'unar' binary on PATH."
            )
        tool_name, exe = cli

        def _run_cli(cmd: List[str], pw: Optional[str], check: bool = False) -> subprocess.CompletedProcess:
            stdin_data = f"{pw}\n" if pw is not None else ""
            try:
                return subprocess.run(
                    cmd,
                    input=stdin_data,
                    capture_output=True,
                    text=True,
                    check=check,
                    timeout=self._CLI_TIMEOUT_SECONDS,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"{tool_name} command timed out after {self._CLI_TIMEOUT_SECONDS}s") from exc

        def _test_cli(pw: Optional[str]) -> bool:
            if tool_name == "unrar":
                cmd = [exe, "t", "-y"]
                if pw is None:
                    cmd.append("-p-")
                cmd.extend(["--", source_path])
            elif tool_name in {"7z", "7zz"}:
                cmd = [exe, "t", "-y"]
                if pw is None:
                    cmd.append("-p")
                cmd.extend(["--", source_path])
            else:
                if pw is not None:
                    raise RuntimeError(
                        "RAR password decryption via 'unar' is disabled because 'unar' does not support passing passwords without exposing them in process arguments. Install 'rarfile', 'unrar', '7z', or '7zz'."
                    )
                cmd = [exe, "-t", source_path]
            res = _run_cli(cmd, pw, check=False)
            return res.returncode == 0

        def _validate_and_extract(dest_dir: str, pw: Optional[str]) -> None:
            dest_base = Path(dest_dir)
            if tool_name == "unrar":
                list_cmd = [exe, "lt", "-y"]
                if pw is None:
                    list_cmd.append("-p-")
                list_cmd.extend(["--", source_path])
                list_res = _run_cli(list_cmd, pw, check=False)
                if list_res.returncode != 0:
                    raise RuntimeError(
                        f"Failed to list RAR archive contents with unrar (exit code {list_res.returncode})."
                    )
                members = self._parse_unrar_listing(list_res.stdout or "")
                for member in members:
                    _safe_extract_path(dest_base, member)

                dest_base.mkdir(parents=True, exist_ok=True)
                dest_with_sep = os.path.join(str(dest_base), "")
                extract_cmd = [exe, "x", "-y", "-ol-"]
                if pw is None:
                    extract_cmd.append("-p-")
                extract_cmd.extend(["--", source_path, dest_with_sep])
                _run_cli(extract_cmd, pw, check=True)
            elif tool_name in {"7z", "7zz"}:
                list_cmd = [exe, "l", "-slt", "-y"]
                if pw is None:
                    list_cmd.append("-p")
                list_cmd.extend(["--", source_path])
                list_res = _run_cli(list_cmd, pw, check=False)
                if list_res.returncode != 0:
                    raise RuntimeError(
                        f"Failed to list RAR archive contents with {tool_name} (exit code {list_res.returncode})."
                    )
                members = self._parse_7z_listing(list_res.stdout or "")
                for member in members:
                    _safe_extract_path(dest_base, member)

                dest_base.mkdir(parents=True, exist_ok=True)
                extract_cmd = [exe, "x", "-y"]
                if pw is None:
                    extract_cmd.append("-p")
                extract_cmd.extend([f"-o{dest_base}", "--", source_path])
                _run_cli(extract_cmd, pw, check=True)
            else:
                if pw is not None:
                    raise RuntimeError(
                        "RAR password decryption via 'unar' is disabled because 'unar' does not support passing passwords without exposing them in process arguments. Install 'rarfile', 'unrar', '7z', or '7zz'."
                    )
                lsar_exe = self._find_lsar(exe)
                if not lsar_exe:
                    raise RuntimeError(
                        "Pre-validating RAR archives with 'unar' requires 'lsar' on PATH."
                    )
                list_res = _run_cli([lsar_exe, "-j", source_path], None, check=False)
                if list_res.returncode != 0:
                    raise RuntimeError(
                        f"Failed to list RAR archive contents with lsar (exit code {list_res.returncode})."
                    )
                members = self._parse_lsar_listing(list_res.stdout or "")
                for member in members:
                    _safe_extract_path(dest_base, member)

                dest_base.mkdir(parents=True, exist_ok=True)
                _run_cli([exe, "-f", "-o", str(dest_base), source_path], None, check=True)

            self._reject_extracted_symlinks(dest_base)

        if _test_cli(None):
            if not check_only and extract_dir:
                _validate_and_extract(extract_dir, None)
            return ("unencrypted", None)

        if tool_name == "unar" and passwords:
            raise RuntimeError(
                "RAR password decryption via 'unar' is disabled because 'unar' does not support passing passwords without exposing them in process arguments. Install 'rarfile', 'unrar', '7z', or '7zz'."
            )

        matched_pw = None
        for pw in passwords:
            if _test_cli(pw):
                matched_pw = pw
                break
        if matched_pw is None:
            return ("no_match", None)
        if check_only:
            return ("unlocked", matched_pw)
        if not extract_dir:
            raise RuntimeError(
                "RAR files cannot be re-packed without encryption; enable 'Extract archives on decrypt' or 'Check password only'."
            )
        _validate_and_extract(extract_dir, matched_pw)
        return ("unlocked", matched_pw)


class PKCS12FormatHandler(FormatUnlockHandler):
    """Handler for .p12 / .pfx keystores using cryptography."""

    format_name = "pkcs12"
    extensions = (".p12", ".pfx")

    def process(
        self,
        source_path: str,
        passwords: List[str],
        temp_output: Optional[str] = None,
        extract_dir: Optional[str] = None,
        check_only: bool = False,
    ) -> Tuple[str, Optional[str]]:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.serialization import pkcs12

        raw = Path(source_path).read_bytes()
        try:
            pkcs12.load_key_and_certificates(raw, None)
            return ("unencrypted", None)
        except Exception:
            pass

        matched_pw: Optional[str] = None
        loaded = None
        for pw in passwords:
            try:
                loaded = pkcs12.load_key_and_certificates(raw, pw.encode("utf-8"))
                matched_pw = pw
                break
            except Exception:
                continue

        if matched_pw is None or loaded is None:
            return ("no_match", None)
        if check_only:
            return ("unlocked", matched_pw)

        key, cert, cas = loaded
        if temp_output:
            unencrypted_bytes = pkcs12.serialize_key_and_certificates(
                name=Path(source_path).stem.encode("utf-8"),
                key=key,
                cert=cert,
                cas=cas,
                encryption_algorithm=serialization.NoEncryption(),
            )
            Path(temp_output).write_bytes(unencrypted_bytes)
        return ("unlocked", matched_pw)


class PEMKeyFormatHandler(FormatUnlockHandler):
    """Handler for encrypted PEM private keys (.pem, .key) using cryptography."""

    format_name = "pem"
    extensions = (".pem", ".key")

    def process(
        self,
        source_path: str,
        passwords: List[str],
        temp_output: Optional[str] = None,
        extract_dir: Optional[str] = None,
        check_only: bool = False,
    ) -> Tuple[str, Optional[str]]:
        from cryptography.hazmat.primitives import serialization

        raw = Path(source_path).read_bytes()
        try:
            serialization.load_pem_private_key(raw, password=None)
            return ("unencrypted", None)
        except TypeError:
            # Raised by cryptography when key is encrypted and password is None
            pass
        except ValueError as exc:
            raise ValueError(f"Not a valid PEM private key: {exc}") from exc

        matched_pw: Optional[str] = None
        key_obj = None
        for pw in passwords:
            try:
                key_obj = serialization.load_pem_private_key(raw, password=pw.encode("utf-8"))
                matched_pw = pw
                break
            except Exception:
                continue

        if matched_pw is None or key_obj is None:
            return ("no_match", None)
        if check_only:
            return ("unlocked", matched_pw)

        if temp_output:
            pem_bytes = key_obj.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
            Path(temp_output).write_bytes(pem_bytes)
        return ("unlocked", matched_pw)


class FileUnlocker:
    """Centralized multi-format file unlocker orchestrating format strategies."""

    HANDLERS: List[FormatUnlockHandler] = [
        PDFFormatHandler(),
        OfficeFormatHandler(),
        ZipFormatHandler(),
        SevenZipFormatHandler(),
        RarFormatHandler(),
        PKCS12FormatHandler(),
        PEMKeyFormatHandler(),
    ]

    _EXT_MAP: Dict[str, FormatUnlockHandler] = {
        ext: handler for handler in HANDLERS for ext in handler.extensions
    }

    @classmethod
    def get_handler(cls, file_path: str) -> Optional[FormatUnlockHandler]:
        ext = Path(file_path).suffix.lower()
        return cls._EXT_MAP.get(ext)

    @classmethod
    def resolve_extensions(cls, formats: Optional[Iterable[str] | str] = None) -> Tuple[str, ...]:
        """Resolve a format group name or list of extensions into normalized extensions."""
        if not formats:
            return FORMAT_GROUPS["all"]
        if isinstance(formats, str):
            key = formats.strip().lower()
            if key in FORMAT_GROUPS:
                return FORMAT_GROUPS[key]
            items = [x.strip().lower() for x in key.replace(",", " ").split() if x.strip()]
        else:
            items = [str(x).strip().lower() for x in formats if str(x).strip()]

        exts: List[str] = []
        for item in items:
            if item in FORMAT_GROUPS:
                for e in FORMAT_GROUPS[item]:
                    if e not in exts:
                        exts.append(e)
            else:
                e = item if item.startswith(".") else f".{item}"
                if e in cls._EXT_MAP and e not in exts:
                    exts.append(e)
        return tuple(exts) if exts else FORMAT_GROUPS["all"]

    @classmethod
    def resolve_extract_dir(
        cls,
        source_path: str,
        output_dir: Optional[str] = None,
        output_subfolder: str = "",
        output_prefix: str = "",
        output_suffix: str = "",
    ) -> str:
        """Compute a non-colliding extraction folder path for an unlocked archive."""
        src = Path(source_path)
        base_dir = Path(normalize_path(output_dir)) if output_dir else src.parent
        sub = PDFUnlocker._clean_subfolder(output_subfolder)
        dest_parent = base_dir / sub if sub else base_dir
        FileSystemManager.ensure_dir(str(dest_parent))

        folder_name = f"{output_prefix or ''}{src.stem}{output_suffix or ''}"
        candidate = dest_parent / folder_name
        if not candidate.exists():
            return str(candidate)
        idx = 1
        while True:
            alt = dest_parent / f"{folder_name}_{idx}"
            if not alt.exists():
                return str(alt)
            idx += 1

    @classmethod
    def unlock_file(
        cls,
        file_path: str,
        passwords: List[str],
        output_dir: Optional[str] = None,
        output_subfolder: str = "",
        output_prefix: str = "",
        output_suffix: str = "",
        original_subfolder: str = "",
        original_prefix: str = "",
        original_suffix: str = "",
        replace_original: bool = False,
        extract_archives: bool = False,
        check_only: bool = False,
    ) -> FileUnlockEntry:
        norm_path = normalize_path(file_path)
        if not norm_path or not os.path.isfile(norm_path):
            return FileUnlockEntry(
                source_path=str(file_path),
                file_format="unknown",
                status="error",
                error=f"File not found: {file_path}",
            )

        handler = cls.get_handler(norm_path)
        if handler is None:
            return FileUnlockEntry(
                source_path=norm_path,
                file_format="unknown",
                status="error",
                error=f"Unsupported format: {Path(norm_path).suffix or '(no extension)'}",
            )

        do_extract = handler.is_archive and extract_archives and not check_only
        will_relocate_original = bool(
            PDFUnlocker._clean_subfolder(original_subfolder)
            or original_prefix
            or original_suffix
        )
        allow_same_as_source = replace_original or will_relocate_original

        temp_out: Optional[str] = None
        temp_extract: Optional[str] = None
        final_out: Optional[str] = None
        original_dest: Optional[str] = None

        try:
            if not check_only:
                if do_extract:
                    final_out = cls.resolve_extract_dir(
                        norm_path,
                        output_dir=output_dir,
                        output_subfolder=output_subfolder,
                        output_prefix=output_prefix,
                        output_suffix=output_suffix,
                    )
                    temp_extract = tempfile.mkdtemp(
                        prefix=".unlock_ext_", dir=str(Path(final_out).parent)
                    )
                else:
                    final_out = PDFUnlocker.resolve_output_path(
                        norm_path,
                        output_dir=output_dir,
                        output_subfolder=output_subfolder,
                        output_prefix=output_prefix,
                        output_suffix=output_suffix,
                        allow_same_as_source=allow_same_as_source,
                    )
                    dest_parent = str(Path(final_out).parent)
                    fd, temp_out = tempfile.mkstemp(
                        prefix=".file_unlock_",
                        suffix=f".tmp{Path(norm_path).suffix}",
                        dir=dest_parent,
                    )
                    os.close(fd)

            status, matched = handler.process(
                norm_path,
                passwords=passwords,
                temp_output=temp_out,
                extract_dir=temp_extract,
                check_only=check_only,
            )

            if status != "unlocked" or check_only:
                if temp_out and os.path.exists(temp_out):
                    os.unlink(temp_out)
                if temp_extract and os.path.exists(temp_extract):
                    shutil.rmtree(temp_extract, ignore_errors=True)
                return FileUnlockEntry(
                    source_path=norm_path,
                    file_format=handler.format_name,
                    status=status,
                    password=matched,
                )

            if will_relocate_original:
                original_dest = PDFUnlocker.resolve_original_path(
                    norm_path,
                    original_subfolder=original_subfolder,
                    original_prefix=original_prefix,
                    original_suffix=original_suffix,
                )
                if original_dest:
                    shutil.move(norm_path, original_dest)

            assert final_out is not None
            if do_extract and temp_extract:
                os.replace(temp_extract, final_out)
                temp_extract = None
                if replace_original and not will_relocate_original and os.path.exists(norm_path):
                    os.unlink(norm_path)
            elif temp_out:
                os.replace(temp_out, final_out)
                temp_out = None

            return FileUnlockEntry(
                source_path=norm_path,
                file_format=handler.format_name,
                status="unlocked",
                password=matched,
                output_path=final_out,
                original_moved_to=original_dest,
                extracted=do_extract,
            )
        except Exception as exc:
            if temp_out and os.path.exists(temp_out):
                try:
                    os.unlink(temp_out)
                except OSError:
                    pass
            if temp_extract and os.path.exists(temp_extract):
                shutil.rmtree(temp_extract, ignore_errors=True)
            logging.error("Error unlocking %s: %s", norm_path, exc)
            return FileUnlockEntry(
                source_path=norm_path,
                file_format=handler.format_name,
                status="error",
                error=str(exc),
            )

    @classmethod
    def unlock_target(
        cls,
        target_path: str,
        passwords: Iterable[str] | str,
        formats: Optional[Iterable[str] | str] = None,
        output_dir: Optional[str] = None,
        output_subfolder: str = "",
        output_prefix: str = "",
        output_suffix: str = "",
        original_subfolder: str = "",
        original_prefix: str = "",
        original_suffix: str = "",
        replace_original: bool = False,
        extract_archives: bool = False,
        recursive: bool = False,
        pattern: str = "",
        use_regex: bool = False,
        check_only: bool = False,
    ) -> FileUnlockReport:
        if isinstance(passwords, str):
            password_list = [p.strip() for p in passwords.replace(",", "\n").splitlines() if p.strip()]
        else:
            password_list = [str(p) for p in passwords]

        norm_target = normalize_path(target_path)
        if not norm_target or not os.path.exists(norm_target):
            raise FileNotFoundError(f"Target path not found: {target_path}")

        if os.path.isfile(norm_target):
            entry = cls.unlock_file(
                norm_target,
                passwords=password_list,
                output_dir=output_dir,
                output_subfolder=output_subfolder,
                output_prefix=output_prefix,
                output_suffix=output_suffix,
                original_subfolder=original_subfolder,
                original_prefix=original_prefix,
                original_suffix=original_suffix,
                replace_original=replace_original,
                extract_archives=extract_archives,
                check_only=check_only,
            )
            return FileUnlockReport(
                entries=[entry],
                candidate_passwords=list(password_list),
            )

        extensions = cls.resolve_extensions(formats)
        strategy = FileUnlockBatchStrategy(
            passwords=password_list,
            extensions=extensions,
            output_dir=output_dir,
            output_subfolder=output_subfolder,
            output_prefix=output_prefix,
            output_suffix=output_suffix,
            original_subfolder=original_subfolder,
            original_prefix=original_prefix,
            original_suffix=original_suffix,
            replace_original=replace_original,
            extract_archives=extract_archives,
            pattern=pattern,
            use_regex=use_regex,
            check_only=check_only,
            root_dir=norm_target,
        )
        run_batch_operation(norm_target, strategy, recursive=recursive)
        return FileUnlockReport(
            entries=strategy.entries,
            candidate_passwords=list(passwords),
        )


class FileUnlockBatchStrategy(BatchStrategy):
    """Batch strategy for matching and unlocking supported files in a directory."""

    def __init__(
        self,
        passwords: List[str],
        extensions: Tuple[str, ...] = FORMAT_GROUPS["all"],
        output_dir: Optional[str] = None,
        output_subfolder: str = "",
        output_prefix: str = "",
        output_suffix: str = "",
        original_subfolder: str = "",
        original_prefix: str = "",
        original_suffix: str = "",
        replace_original: bool = False,
        extract_archives: bool = False,
        pattern: str = "",
        use_regex: bool = False,
        check_only: bool = False,
        root_dir: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.passwords = passwords
        self._extensions = extensions
        self.output_dir = output_dir
        self.output_subfolder = output_subfolder
        self.output_prefix = output_prefix
        self.output_suffix = output_suffix
        self.original_subfolder = original_subfolder
        self.original_prefix = original_prefix
        self.original_suffix = original_suffix
        self.replace_original = replace_original
        self.extract_archives = extract_archives
        self.pattern = pattern.strip() if pattern else ""
        self.check_only = check_only
        self.matcher: Optional[PatternContext] = None
        if self.pattern:
            matching_strategy = (
                RegexMatchingStrategy() if use_regex else SimpleMatchingStrategy()
            )
            self.matcher = PatternContext(matching_strategy)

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
        self.entries: List[FileUnlockEntry] = []

    def get_extensions(self) -> Optional[Iterable[str]]:
        return self._extensions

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
        entry = FileUnlocker.unlock_file(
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
            extract_archives=self.extract_archives,
            check_only=self.check_only,
        )
        if entry.output_path:
            self._created_paths.add(normalize_path(entry.output_path))
        if entry.original_moved_to:
            self._created_paths.add(normalize_path(entry.original_moved_to))
        self.entries.append(entry)
        if entry.status == "unlocked":
            return entry.output_path or entry.source_path
        return None

"""Find and safely clean duplicate files by size and SHA-256 content hash."""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from utils.tool_registry import register_tool

PARTIAL_HASH_BYTES = 65536
HASH_CHUNK_BYTES = 65536


@dataclass
class DuplicateGroup:
    """A set of files sharing identical size and SHA-256 hash."""

    sha256: str
    size: int
    files: List[str]
    kept_file: str = ""
    removed_files: List[str] = field(default_factory=list)


@dataclass
class DuplicateReport:
    """Summary of duplicate scan and optional cleanup."""

    directory: str
    scanned_files: int = 0
    groups: List[DuplicateGroup] = field(default_factory=list)
    mode: str = "preview"
    quarantine_dir: Optional[str] = None
    cancelled: bool = False
    errors: List[str] = field(default_factory=list)

    @property
    def duplicate_file_count(self) -> int:
        return sum(max(0, len(g.files) - 1) for g in self.groups)

    @property
    def reclaimable_bytes(self) -> int:
        return sum(g.size * max(0, len(g.files) - 1) for g in self.groups)


def _hash_file(path: str, max_bytes: Optional[int] = None) -> str:
    h = hashlib.sha256()
    remaining = max_bytes
    with open(path, "rb") as f:
        while True:
            read_size = HASH_CHUNK_BYTES if remaining is None else min(HASH_CHUNK_BYTES, remaining)
            if read_size <= 0:
                break
            chunk = f.read(read_size)
            if not chunk:
                break
            h.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
    return h.hexdigest()


def _pick_kept_file(paths: List[str], keep: str) -> str:
    if keep == "newest":
        return max(paths, key=lambda p: (os.path.getmtime(p), p))
    if keep == "shortest_path":
        return min(paths, key=lambda p: (len(p), p))
    # Default: oldest
    return min(paths, key=lambda p: (os.path.getmtime(p), p))


def _unique_quarantine_dest(quarantine_root: Path, base_dir: Path, src_path: Path) -> Path:
    try:
        rel = src_path.relative_to(base_dir)
    except ValueError:
        rel = Path(src_path.name)
    candidate = quarantine_root / rel
    candidate.parent.mkdir(parents=True, exist_ok=True)
    if not candidate.exists() and not candidate.is_symlink():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    idx = 1
    while True:
        alt = candidate.with_name(f"{stem}_{idx}{suffix}")
        if not alt.exists() and not alt.is_symlink():
            return alt
        idx += 1


def find_duplicates(
    directory: str,
    recursive: bool = True,
    min_size_bytes: int = 1,
    cancel_event: Optional[threading.Event] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    exclude_dirs: Optional[Iterable[str | Path]] = None,
) -> DuplicateReport:
    """Scan a directory for duplicate files using size -> partial hash -> full SHA-256."""
    base_dir = Path(directory).resolve()
    if not base_dir.is_dir():
        raise NotADirectoryError(f"Directory does not exist: {directory}")

    excluded_roots = {Path(p).resolve() for p in (exclude_dirs or ())} - {base_dir}
    report = DuplicateReport(directory=str(base_dir))
    by_size: Dict[int, List[str]] = {}

    iterator = os.walk(base_dir) if recursive else [(str(base_dir), [], os.listdir(base_dir))]
    for root, dirs, files in iterator:
        dirs[:] = [
            d
            for d in dirs
            if d not in {".git", "__pycache__", "_duplicates_quarantine"}
            and (Path(root) / d).resolve() not in excluded_roots
        ]
        for fname in files:
            if cancel_event and cancel_event.is_set():
                report.cancelled = True
                return report
            fpath = os.path.join(root, fname)
            if not os.path.isfile(fpath) or os.path.islink(fpath):
                continue
            try:
                size = os.path.getsize(fpath)
            except OSError as exc:
                report.errors.append(f"{fpath}: {exc}")
                continue
            report.scanned_files += 1
            if size >= max(0, int(min_size_bytes)):
                by_size.setdefault(size, []).append(fpath)

    size_candidates = [(sz, paths) for sz, paths in by_size.items() if len(paths) > 1]
    total_candidates = sum(len(paths) for _, paths in size_candidates)
    processed = 0

    for size, paths in sorted(size_candidates, key=lambda item: item[0], reverse=True):
        by_partial: Dict[str, List[str]] = {}
        for fpath in paths:
            if cancel_event and cancel_event.is_set():
                report.cancelled = True
                return report
            try:
                phash = _hash_file(fpath, max_bytes=PARTIAL_HASH_BYTES)
                by_partial.setdefault(phash, []).append(fpath)
            except OSError as exc:
                report.errors.append(f"{fpath}: {exc}")
            processed += 1
            if progress_callback and total_candidates:
                progress_callback(processed, total_candidates, f"Hashing {os.path.basename(fpath)}")

        for partial_group in by_partial.values():
            if len(partial_group) < 2:
                continue
            by_full: Dict[str, List[str]] = {}
            for fpath in partial_group:
                if cancel_event and cancel_event.is_set():
                    report.cancelled = True
                    return report
                try:
                    fhash = _hash_file(fpath, max_bytes=None)
                    by_full.setdefault(fhash, []).append(fpath)
                except OSError as exc:
                    report.errors.append(f"{fpath}: {exc}")

            for full_hash, dup_files in by_full.items():
                if len(dup_files) > 1:
                    report.groups.append(
                        DuplicateGroup(sha256=full_hash, size=size, files=sorted(dup_files))
                    )

    return report


@register_tool(
    name="duplicate_finder",
    category="File Management",
    description="Find duplicate files by size and SHA-256 hash with dry-run, quarantine, or delete.",
    label="Duplicate Finder",
)
def clean_duplicates(
    directory: str,
    recursive: bool = True,
    mode: str = "preview",
    keep: str = "oldest",
    min_size_bytes: int = 1,
    quarantine_dir: Optional[str] = None,
    cancel_event: Optional[threading.Event] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> DuplicateReport:
    """Find duplicates and optionally quarantine or delete extra copies."""
    if mode not in {"preview", "quarantine", "delete"}:
        raise ValueError(f"Unsupported mode: {mode}")
    if keep not in {"oldest", "newest", "shortest_path"}:
        raise ValueError(f"Unsupported keep strategy: {keep}")

    base_dir = Path(directory).resolve()
    q_root = Path(quarantine_dir).resolve() if quarantine_dir else (base_dir / "_duplicates_quarantine")
    exclude_dirs = (q_root,) if mode == "quarantine" else None

    report = find_duplicates(
        directory=directory,
        recursive=recursive,
        min_size_bytes=min_size_bytes,
        cancel_event=cancel_event,
        progress_callback=progress_callback,
        exclude_dirs=exclude_dirs,
    )
    report.mode = mode
    if report.cancelled:
        return report

    base_dir = Path(report.directory)
    if mode == "quarantine":
        report.quarantine_dir = str(q_root)

    for group in report.groups:
        if cancel_event and cancel_event.is_set():
            report.cancelled = True
            break
        try:
            kept = _pick_kept_file(group.files, keep=keep)
        except OSError as exc:
            report.errors.append(f"{group.sha256}: {exc}")
            continue
        group.kept_file = kept
        if mode == "preview":
            continue
        for fpath in group.files:
            if fpath == kept:
                continue
            try:
                if mode == "quarantine":
                    dest = _unique_quarantine_dest(q_root, base_dir, Path(fpath))
                    shutil.move(fpath, str(dest))
                elif mode == "delete":
                    os.remove(fpath)
                group.removed_files.append(fpath)
            except OSError as exc:
                report.errors.append(f"{fpath}: {exc}")

    return report

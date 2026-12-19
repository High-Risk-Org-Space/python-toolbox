"""Create standard or password-protected ZIP and 7z archives."""

from __future__ import annotations

import os
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Callable, Iterable, List, Optional

import py7zr
import pyzipper

from utils.tool_registry import register_tool


def _collect_inputs(
    source_path: Path,
    exclude_paths: Optional[Iterable[Path]] = None,
) -> List[tuple[Path, str]]:
    excluded = {p.resolve() for p in (exclude_paths or ())}
    if source_path.is_file():
        if source_path.resolve() in excluded:
            return []
        return [(source_path, source_path.name)]
    if source_path.is_dir():
        items: List[tuple[Path, str]] = []
        for root, dirs, files in os.walk(source_path):
            dirs[:] = sorted(d for d in dirs if d not in {".git", "__pycache__"})
            for fname in sorted(files):
                fpath = Path(root) / fname
                if fpath.is_file() and not fpath.is_symlink():
                    if fpath.resolve() in excluded:
                        continue
                    rel = fpath.relative_to(source_path.parent)
                    items.append((fpath, str(rel)))
        return items
    raise FileNotFoundError(f"Source path not found: {source_path}")


def _write_entries(
    writer: object,
    entries: List[tuple[Path, str]],
    cancel_event: Optional[threading.Event],
    progress_callback: Optional[Callable[[int, int, str], None]],
) -> None:
    total = max(1, len(entries))
    for idx, (fpath, arcname) in enumerate(entries, start=1):
        if cancel_event and cancel_event.is_set():
            raise InterruptedError("Archive creation cancelled.")
        writer.write(str(fpath), arcname=arcname)
        if progress_callback:
            progress_callback(idx, total, f"Added {arcname}")


@register_tool(
    name="archive_creator",
    category="File Management",
    description="Create ZIP (AES-256) or 7z archives with optional password protection.",
    label="Archive Creator",
)
def create_archive(
    source_path: str,
    output_path: Optional[str] = None,
    archive_format: str = "zip",
    password: Optional[str] = None,
    cancel_event: Optional[threading.Event] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> str:
    """Archive a file or directory into a .zip or .7z archive."""
    src = Path(source_path).resolve()
    fmt = archive_format.lower().lstrip(".")
    if fmt not in {"zip", "7z"}:
        raise ValueError(f"Unsupported archive format: {archive_format}")

    if output_path:
        dest = Path(output_path).resolve()
    else:
        dest = src.with_suffix(f".{fmt}") if src.is_file() else src.parent / f"{src.name}.{fmt}"
    dest.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(
        dir=dest.parent,
        prefix=f".{dest.name}.",
        suffix=f".{fmt}",
        delete=False,
    ) as tf:
        tmp_path = Path(tf.name)

    try:
        entries = _collect_inputs(src, exclude_paths=(dest, tmp_path))
        if cancel_event and cancel_event.is_set():
            raise InterruptedError("Archive creation cancelled.")
        pw = password.strip() if password and password.strip() else None

        if fmt == "zip":
            if pw:
                with pyzipper.AESZipFile(
                    tmp_path,
                    "w",
                    compression=pyzipper.ZIP_DEFLATED,
                    encryption=pyzipper.WZ_AES,
                ) as zf:
                    zf.setpassword(pw.encode("utf-8"))
                    _write_entries(zf, entries, cancel_event, progress_callback)
            else:
                with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    _write_entries(zf, entries, cancel_event, progress_callback)
        else:
            with py7zr.SevenZipFile(tmp_path, "w", password=pw) as szf:
                _write_entries(szf, entries, cancel_event, progress_callback)

        os.replace(tmp_path, dest)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise

    return str(dest)

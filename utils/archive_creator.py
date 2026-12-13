"""Create standard or password-protected ZIP and 7z archives."""

from __future__ import annotations

import os
import threading
import zipfile
from pathlib import Path
from typing import Callable, List, Optional

import py7zr
import pyzipper

from utils.tool_registry import register_tool


def _collect_inputs(source_path: Path) -> List[tuple[Path, str]]:
    if source_path.is_file():
        return [(source_path, source_path.name)]
    if source_path.is_dir():
        items: List[tuple[Path, str]] = []
        for root, dirs, files in os.walk(source_path):
            dirs[:] = sorted(d for d in dirs if d not in {".git", "__pycache__"})
            for fname in sorted(files):
                fpath = Path(root) / fname
                if fpath.is_file() and not fpath.is_symlink():
                    rel = fpath.relative_to(source_path.parent)
                    items.append((fpath, str(rel)))
        return items
    raise FileNotFoundError(f"Source path not found: {source_path}")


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

    entries = _collect_inputs(src)
    total = max(1, len(entries))
    pw = password.strip() if password and password.strip() else None

    if fmt == "zip":
        if pw:
            with pyzipper.AESZipFile(
                dest,
                "w",
                compression=pyzipper.ZIP_DEFLATED,
                encryption=pyzipper.WZ_AES,
            ) as zf:
                zf.setpassword(pw.encode("utf-8"))
                for idx, (fpath, arcname) in enumerate(entries, start=1):
                    if cancel_event and cancel_event.is_set():
                        raise InterruptedError("Archive creation cancelled.")
                    zf.write(str(fpath), arcname=arcname)
                    if progress_callback:
                        progress_callback(idx, total, f"Added {arcname}")
        else:
            with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for idx, (fpath, arcname) in enumerate(entries, start=1):
                    if cancel_event and cancel_event.is_set():
                        raise InterruptedError("Archive creation cancelled.")
                    zf.write(str(fpath), arcname=arcname)
                    if progress_callback:
                        progress_callback(idx, total, f"Added {arcname}")
    else:
        with py7zr.SevenZipFile(dest, "w", password=pw) as szf:
            for idx, (fpath, arcname) in enumerate(entries, start=1):
                if cancel_event and cancel_event.is_set():
                    raise InterruptedError("Archive creation cancelled.")
                szf.write(str(fpath), arcname=arcname)
                if progress_callback:
                    progress_callback(idx, total, f"Added {arcname}")

    return str(dest)

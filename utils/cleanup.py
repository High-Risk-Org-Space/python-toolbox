"""Clean up workspace data, temp, and work directories safely.

Inspects DATA_DIR, TEMP_DIR, and WORK_DIR before taking any action:
- On a fresh/empty instance (no files present), skips unnecessary warnings.
- On an instance with existing data, reports exactly what will be removed
  (folder counts, total size, and sample paths) before deletion.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import utils.global_variables as gv


@dataclass
class FolderSummary:
    """Summary of contents inside a managed cleanup directory."""

    label: str
    path: str
    exists: bool
    file_count: int = 0
    dir_count: int = 0
    total_bytes: int = 0
    sample_items: List[str] = field(default_factory=list)

    @property
    def has_data(self) -> bool:
        return self.file_count > 0 or self.dir_count > 0


def _format_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{num_bytes} B"


def inspect_cleanup_targets(
    targets: Optional[List[Tuple[str, str]]] = None,
    preview_limit: int = 10,
) -> List[FolderSummary]:
    """Inspect managed directories and summarize what would be removed."""
    if targets is None:
        targets = [
            ("data", gv.DATA_DIR),
            ("temp", gv.TEMP_DIR),
            ("work", gv.WORK_DIR),
        ]

    summaries: List[FolderSummary] = []
    for label, dir_path in targets:
        p = Path(dir_path)
        if not p.exists():
            summaries.append(FolderSummary(label=label, path=dir_path, exists=False))
            continue

        file_count = 0
        dir_count = 0
        total_bytes = 0
        samples: List[str] = []

        for root, dirs, files in os.walk(p):
            dirs.sort()
            files.sort()
            root_path = Path(root)
            for d in dirs:
                dir_count += 1
                if len(samples) < preview_limit:
                    rel = (root_path / d).relative_to(p)
                    samples.append(f"{rel}/")
            for f in files:
                file_count += 1
                fp = root_path / f
                try:
                    total_bytes += fp.stat().st_size
                except OSError:
                    pass
                if len(samples) < preview_limit:
                    rel = fp.relative_to(p)
                    samples.append(str(rel))

        summaries.append(
            FolderSummary(
                label=label,
                path=dir_path,
                exists=True,
                file_count=file_count,
                dir_count=dir_count,
                total_bytes=total_bytes,
                sample_items=samples,
            )
        )

    return summaries


def format_cleanup_preview(summaries: List[FolderSummary]) -> str:
    """Format a human-readable report of files/folders that will be removed."""
    populated = [s for s in summaries if s.has_data]
    if not populated:
        return "Nothing to clean: data, temp, and work folders are empty."

    lines = ["The following items will be removed:"]
    for s in populated:
        lines.append(
            f"\n[{s.label}] {s.path} "
            f"({s.file_count} file(s), {s.dir_count} subfolder(s), {_format_size(s.total_bytes)}):"
        )
        for item in s.sample_items:
            lines.append(f"  - {item}")
        total_entries = s.file_count + s.dir_count
        remaining = total_entries - len(s.sample_items)
        if remaining > 0:
            lines.append(f"  ... and {remaining} more item(s)")
    return "\n".join(lines)


def cleanup(
    confirm_delete: bool = False,
    targets: Optional[List[Tuple[str, str]]] = None,
) -> str:
    """Clean up data, temp, and work directories.

    - If all target directories are missing or empty (new instance), quietly
      ensures they exist without showing an unnecessary warning.
    - If data is present and confirm_delete is False, returns a detailed preview
      of what will be removed without deleting anything.
    - If data is present and confirm_delete is True, deletes and recreates the
      populated directories.
    """
    summaries = inspect_cleanup_targets(targets=targets)
    populated = [s for s in summaries if s.has_data]

    if not populated:
        for s in summaries:
            os.makedirs(s.path, exist_ok=True)
        return "Nothing to clean: data, temp, and work folders are empty."

    preview = format_cleanup_preview(summaries)
    if not confirm_delete:
        return (
            f"{preview}\n\n"
            "Preview only — no files were deleted. "
            "Enable 'Confirm Delete' (or confirm at the prompt) to proceed."
        )

    for s in populated:
        if os.path.exists(s.path):
            shutil.rmtree(s.path)
        os.makedirs(s.path, exist_ok=True)
    for s in summaries:
        os.makedirs(s.path, exist_ok=True)

    total_files = sum(s.file_count for s in populated)
    total_bytes = sum(s.total_bytes for s in populated)
    return (
        f"Cleanup complete. Removed {total_files} file(s) "
        f"({_format_size(total_bytes)}) across {len(populated)} folder(s)."
    )


def _cli() -> None:
    summaries = inspect_cleanup_targets()
    populated = [s for s in summaries if s.has_data]
    if not populated:
        for s in summaries:
            os.makedirs(s.path, exist_ok=True)
        print("Nothing to clean: data, temp, and work folders are empty.")
        return

    print(format_cleanup_preview(summaries))
    print()
    confirm = input("Proceed with deleting the items listed above? (y/n): ").strip()
    if confirm.lower() != "y":
        print("Cleanup aborted.")
        return
    print(cleanup(confirm_delete=True))


if __name__ == "__main__":
    _cli()

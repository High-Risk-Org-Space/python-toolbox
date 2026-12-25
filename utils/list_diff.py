"""Compare sets of lines or regex-extracted items across multiple files or directories."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

from utils.tool_registry import register_tool


@dataclass
class ListDiffReport:
    """Comparison summary across two or more files."""

    files: List[str] = field(default_factory=list)
    common_items: List[str] = field(default_factory=list)
    missing_by_file: Dict[str, List[str]] = field(default_factory=dict)
    unique_by_file: Dict[str, List[str]] = field(default_factory=dict)
    total_union_count: int = 0


def _extract_items_from_file(
    file_path: Path,
    regex_pattern: Optional[str] = None,
    ignore_empty: bool = True,
) -> Set[str]:
    text = file_path.read_text(encoding="utf-8-sig", errors="replace")
    if regex_pattern and regex_pattern.strip():
        compiled = re.compile(regex_pattern)
        items: Set[str] = set()
        for match in compiled.finditer(text):
            val = next((g for g in match.groups() if g is not None), match.group(0))
            val = val.strip()
            if val or not ignore_empty:
                items.add(val)
        return items

    items = set()
    for line in text.splitlines():
        cleaned = line.strip()
        if cleaned or not ignore_empty:
            items.add(cleaned)
    return items


@register_tool(
    name="list_diff",
    category="Text Tools",
    description="Compare lines or regex-extracted items across multiple files (modlists, configs, lists).",
    label="List / Set Diff",
)
def compare_file_sets(
    file_paths: Optional[List[str]] = None,
    directory: Optional[str] = None,
    extension: str = ".html",
    regex_pattern: Optional[str] = None,
) -> ListDiffReport:
    """Compare extracted item sets across files and report common, missing, and unique entries."""
    resolved_files: List[Path] = []
    if directory and directory.strip():
        base = Path(directory.strip()).resolve()
        if not base.is_dir():
            raise NotADirectoryError(f"Directory not found: {directory}")
        ext = extension.strip().lower()
        if ext and not ext.startswith("."):
            ext = f".{ext}"
        for entry in sorted(os.listdir(base)):
            p = base / entry
            if p.is_file() and (not ext or p.suffix.lower() == ext):
                resolved_files.append(p)
    elif file_paths:
        for raw in file_paths:
            if str(raw).strip():
                p = Path(str(raw).strip()).resolve()
                if not p.is_file():
                    raise FileNotFoundError(f"File not found: {raw}")
                resolved_files.append(p)

    resolved_files = list(dict.fromkeys(resolved_files))
    if len(resolved_files) < 2:
        raise ValueError("Provide at least 2 files (or a directory with at least 2 matching files) to compare.")

    per_file_sets: Dict[str, Set[str]] = {
        str(p): _extract_items_from_file(p, regex_pattern=regex_pattern)
        for p in resolved_files
    }
    union_set: Set[str] = set().union(*per_file_sets.values())
    common_set: Set[str] = set.intersection(*per_file_sets.values()) if per_file_sets else set()

    report = ListDiffReport(
        files=list(per_file_sets.keys()),
        common_items=sorted(common_set),
        total_union_count=len(union_set),
    )
    for fname, items in per_file_sets.items():
        others_union = set().union(*(s for other, s in per_file_sets.items() if other != fname))
        report.missing_by_file[fname] = sorted(union_set - items)
        report.unique_by_file[fname] = sorted(items - others_union)

    return report

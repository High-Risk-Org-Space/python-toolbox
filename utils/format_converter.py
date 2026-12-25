"""Convert structured text (JSON, YAML, CSV), encode/decode Base64/URL, and preview regex."""

from __future__ import annotations

import base64
import csv
import datetime
import io
import json
import re
import urllib.parse
from typing import Any, Dict, List

import yaml

from utils.tool_registry import register_tool


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


@register_tool(
    name="format_converter",
    category="Text Tools",
    description="Convert JSON <-> YAML <-> CSV, encode/decode Base64/URL, and test regex.",
    label="Format & Regex",
)
def convert_structured_text(text: str, source_format: str, target_format: str) -> str:
    """Convert structured data between json, yaml, and csv."""
    src_fmt = source_format.lower().strip()
    dst_fmt = target_format.lower().strip()
    if src_fmt not in {"json", "yaml", "csv"}:
        raise ValueError(f"Unsupported source format: {source_format}")
    if dst_fmt not in {"json", "yaml", "csv"}:
        raise ValueError(f"Unsupported target format: {target_format}")

    if src_fmt == "json":
        data = json.loads(text)
    elif src_fmt == "yaml":
        data = yaml.safe_load(text)
    else:
        reader = csv.DictReader(io.StringIO(text))
        data = list(reader)

    if dst_fmt == "json":
        return json.dumps(data, indent=2, ensure_ascii=False, default=_json_default)
    if dst_fmt == "yaml":
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)

    # Target is CSV
    if isinstance(data, dict):
        rows: List[Dict[str, Any]] = [data]
    elif isinstance(data, list) and all(isinstance(r, dict) for r in data):
        rows = data
    else:
        raise ValueError("CSV output requires a JSON/YAML object or list of objects.")

    if not rows:
        return ""
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            skey = str(key)
            if skey not in fieldnames:
                fieldnames.append(skey)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({str(k): v for k, v in row.items()})
    return buf.getvalue()


def transform_encoding(text: str, operation: str) -> str:
    """Apply Base64 or URL encode/decode transformations."""
    op = operation.lower().strip()
    if op == "base64_encode":
        return base64.b64encode(text.encode("utf-8")).decode("ascii")
    if op == "base64_decode":
        cleaned = "".join(text.split())
        return base64.b64decode(cleaned.encode("ascii"), validate=True).decode("utf-8")
    if op == "url_encode":
        return urllib.parse.quote(text, safe="")
    if op == "url_decode":
        return urllib.parse.unquote(text)
    raise ValueError(f"Unsupported encoding operation: {operation}")


def regex_preview_replace(
    text: str,
    pattern: str,
    replacement: str = "",
    ignore_case: bool = False,
    multiline: bool = False,
    dotall: bool = False,
) -> Dict[str, Any]:
    """Run regex findall and sub preview, returning match count, matches, and replaced text."""
    flags = 0
    if ignore_case:
        flags |= re.IGNORECASE
    if multiline:
        flags |= re.MULTILINE
    if dotall:
        flags |= re.DOTALL

    compiled = re.compile(pattern, flags)
    matches = [m.group(0) for m in compiled.finditer(text)]
    replaced = compiled.sub(replacement, text)
    return {
        "match_count": len(matches),
        "matches": matches,
        "replaced_text": replaced,
    }

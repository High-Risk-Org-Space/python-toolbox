"""Inspect and strip EXIF/metadata from images, audio, and video files."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PIL import ExifTags, Image, ImageOps

from core.media import MediaProcessor
from utils.tool_registry import register_tool

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tiff", ".tif"}
AV_EXTENSIONS = set(MediaProcessor.MEDIA_EXTENSIONS["video"] + MediaProcessor.MEDIA_EXTENSIONS["audio"])


@dataclass
class MetadataStripReport:
    """Summary of batch metadata stripping."""

    processed: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    cancelled: bool = False


def inspect_metadata(file_path: str) -> Dict[str, Any]:
    """Return a dictionary of image EXIF/info tags or ffprobe media metadata."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")

    ext = path.suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        with Image.open(path) as img:
            result: Dict[str, Any] = {
                "type": "image",
                "format": img.format,
                "size": f"{img.width}x{img.height}",
                "mode": img.mode,
                "info_keys": sorted(str(k) for k in img.info.keys() if k != "icc_profile"),
                "exif": {},
            }
            exif = img.getexif()
            if exif:
                for tag_id, val in exif.items():
                    tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                    result["exif"][str(tag_name)] = repr(val) if isinstance(val, bytes) else str(val)
            return result

    if ext in AV_EXTENSIONS:
        info = MediaProcessor._get_media_info(str(path))
        fmt = info.get("format", {})
        return {
            "type": "media",
            "format_name": fmt.get("format_name"),
            "duration": fmt.get("duration"),
            "tags": fmt.get("tags", {}),
            "streams": [
                {
                    "codec_type": s.get("codec_type"),
                    "codec_name": s.get("codec_name"),
                    "tags": s.get("tags", {}),
                }
                for s in info.get("streams", [])
            ],
        }

    raise ValueError(f"Unsupported file type for metadata inspection: {ext}")


def _strip_image_metadata(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        transposed = ImageOps.exif_transpose(img)
        fmt = img.format or src.suffix.lstrip(".").upper()
        if fmt.upper() == "JPG":
            fmt = "JPEG"
        palette = None
        if transposed.mode == "P":
            if "transparency" in transposed.info:
                transposed = transposed.convert("RGBA")
            else:
                palette = transposed.getpalette()
        elif transposed.mode == "PA":
            transposed = transposed.convert("RGBA")
        # Copy raw pixel data into a clean image without exif/info metadata
        clean = Image.frombytes(transposed.mode, transposed.size, transposed.tobytes())
        if palette is not None:
            clean.putpalette(palette)
        if fmt.upper() == "JPEG" and clean.mode not in ("RGB", "L"):
            clean = clean.convert("RGB")
        fd, tmp_path = tempfile.mkstemp(prefix=".strip_", suffix=dest.suffix, dir=str(dest.parent))
        os.close(fd)
        try:
            save_kwargs = {"quality": 95} if fmt.upper() in {"JPEG", "WEBP"} else {}
            clean.save(tmp_path, format=fmt, **save_kwargs)
            os.replace(tmp_path, dest)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise


def _strip_av_metadata(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".strip_", suffix=src.suffix, dir=str(dest.parent))
    os.close(fd)
    try:
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(src),
            "-map_metadata",
            "-1",
            "-c",
            "copy",
            tmp_path,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or f"ffmpeg exited with {res.returncode}")
        os.replace(tmp_path, dest)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def strip_metadata(
    file_path: str,
    output_path: Optional[str] = None,
    in_place: bool = False,
) -> str:
    """Strip EXIF/container metadata from a single image or audio/video file."""
    src = Path(file_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")

    if in_place:
        dest = src
    elif output_path:
        dest = Path(output_path).resolve()
    else:
        dest = src.with_name(f"{src.stem}_clean{src.suffix}")

    ext = src.suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        _strip_image_metadata(src, dest)
    elif ext in AV_EXTENSIONS:
        _strip_av_metadata(src, dest)
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    return str(dest)


@register_tool(
    name="metadata_stripper",
    category="Media Tools",
    description="Inspect and strip EXIF/GPS/tag metadata from images, audio, and video.",
    label="Metadata Stripper",
)
def batch_strip_metadata(
    target_path: str,
    output_dir: Optional[str] = None,
    in_place: bool = False,
    recursive: bool = False,
    cancel_event: Optional[threading.Event] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> MetadataStripReport:
    """Strip metadata from a file or all supported media files in a directory."""
    target = Path(target_path).resolve()
    report = MetadataStripReport()

    if target.is_file():
        out = None if in_place else (str(Path(output_dir) / target.name) if output_dir else None)
        dest = strip_metadata(str(target), output_path=out, in_place=in_place)
        report.processed.append(dest)
        return report

    if not target.is_dir():
        raise FileNotFoundError(f"Target not found: {target_path}")

    files: List[Path] = []
    iterator = os.walk(target) if recursive else [(str(target), [], os.listdir(target))]
    for root, _, fnames in iterator:
        for fname in sorted(fnames):
            p = Path(root) / fname
            if p.is_file() and p.suffix.lower() in (IMAGE_EXTENSIONS | AV_EXTENSIONS):
                files.append(p)

    total = max(1, len(files))
    for idx, fpath in enumerate(files, start=1):
        if cancel_event and cancel_event.is_set():
            report.cancelled = True
            break
        try:
            if in_place:
                dest = strip_metadata(str(fpath), in_place=True)
            elif output_dir:
                rel = fpath.relative_to(target)
                dest_path = Path(output_dir).resolve() / rel
                dest = strip_metadata(str(fpath), output_path=str(dest_path), in_place=False)
            else:
                dest = strip_metadata(str(fpath), in_place=False)
            report.processed.append(dest)
        except Exception as exc:
            report.errors.append(f"{fpath}: {exc}")
        if progress_callback:
            progress_callback(idx, total, f"Stripped {fpath.name}")

    return report

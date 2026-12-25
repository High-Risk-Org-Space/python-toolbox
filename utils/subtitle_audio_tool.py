"""Extract audio from video, convert LRC subtitles to VTT/SRT, and mux subtitles."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from utils.tool_registry import register_tool

_LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")


def _format_timestamp(seconds: float, use_comma: bool) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3600000)
    minutes, rem = divmod(rem, 60000)
    secs, millis = divmod(rem, 1000)
    sep = "," if use_comma else "."
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{millis:03d}"


def parse_lrc(content: str) -> List[Tuple[float, str]]:
    """Parse LRC lyric lines into sorted (timestamp_seconds, text) tuples."""
    cues: List[Tuple[float, str]] = []
    for raw_line in content.splitlines():
        matches = list(_LRC_TIME_RE.finditer(raw_line))
        if not matches:
            continue
        text = _LRC_TIME_RE.sub("", raw_line).strip()
        if not text:
            continue
        for m in matches:
            mins = int(m.group(1))
            secs = int(m.group(2))
            frac = m.group(3) or "0"
            millis = int(frac.ljust(3, "0")[:3])
            ts = mins * 60 + secs + millis / 1000.0
            cues.append((ts, text))
    cues.sort(key=lambda item: item[0])
    return cues


@register_tool(
    name="subtitle_audio_tool",
    category="Media Tools",
    description="Convert LRC subtitles to VTT/SRT, extract audio from video, or mux subtitles.",
    label="Subtitle & Audio",
)
def convert_lrc_file(
    input_path: str,
    output_format: str = "vtt",
    output_dir: Optional[str] = None,
) -> str:
    """Convert an .lrc file to .vtt or .srt without external dependencies."""
    src = Path(input_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Subtitle file not found: {input_path}")

    fmt = output_format.strip().lower().lstrip(".")
    if fmt not in {"vtt", "srt"}:
        raise ValueError(f"Unsupported subtitle format: {output_format}")

    cues = parse_lrc(src.read_text(encoding="utf-8-sig", errors="replace"))
    out_dir = Path(output_dir).resolve() if output_dir else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{src.stem}.{fmt}"

    lines: List[str] = ["WEBVTT", ""] if fmt == "vtt" else []
    use_comma = fmt == "srt"
    for idx, (start, text) in enumerate(cues):
        end = cues[idx + 1][0] if idx + 1 < len(cues) else start + 4.0
        if end <= start:
            end = start + 2.0
        if fmt == "srt":
            lines.append(str(idx + 1))
        lines.append(f"{_format_timestamp(start, use_comma)} --> {_format_timestamp(end, use_comma)}")
        lines.append(text)
        lines.append("")

    dest.write_text("\n".join(lines), encoding="utf-8")
    return str(dest)


def batch_lrc_convert(
    directory: str,
    output_format: str = "vtt",
    recursive: bool = False,
) -> List[str]:
    """Batch convert all .lrc files in a directory to .vtt or .srt."""
    base = Path(directory).resolve()
    if not base.is_dir():
        raise NotADirectoryError(f"Directory not found: {directory}")
    converted: List[str] = []
    iterator = os.walk(base) if recursive else [(str(base), [], os.listdir(base))]
    for root, _, files in iterator:
        for fname in sorted(files):
            if fname.lower().endswith(".lrc"):
                candidate = os.path.join(root, fname)
                if os.path.isfile(candidate):
                    converted.append(convert_lrc_file(candidate, output_format=output_format))
    return converted


def extract_audio(
    video_path: str,
    output_format: str = "mp3",
    output_dir: Optional[str] = None,
) -> str:
    """Extract the audio track from a video file using MediaProcessor / ffmpeg."""
    src = Path(video_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")
    fmt = output_format.strip().lower().lstrip(".")
    if not fmt:
        raise ValueError(f"Unsupported audio format: {output_format}")
    out_dir = Path(output_dir).resolve() if output_dir else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{src.stem}.{fmt}"

    cmd = ["ffmpeg", "-y", "-i", str(src), "-vn", str(dest)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"ffmpeg exited with {res.returncode}")
    return str(dest)


def mux_subtitle(
    video_path: str,
    subtitle_path: str,
    output_path: Optional[str] = None,
) -> str:
    """Mux an external .srt/.vtt subtitle file into a video container."""
    vsrc = Path(video_path).resolve()
    ssrc = Path(subtitle_path).resolve()
    if not vsrc.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")
    if not ssrc.is_file():
        raise FileNotFoundError(f"Subtitle file not found: {subtitle_path}")

    dest = Path(output_path).resolve() if output_path else vsrc.with_name(f"{vsrc.stem}_subtitled{vsrc.suffix}")
    dest.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(vsrc),
        "-i",
        str(ssrc),
        "-c",
        "copy",
        "-c:s",
        "mov_text" if dest.suffix.lower() == ".mp4" else "srt",
        str(dest),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"ffmpeg exited with {res.returncode}")
    return str(dest)

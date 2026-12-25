"""Unit tests for utils.subtitle_audio_tool edge cases."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from utils.subtitle_audio_tool import (
    batch_lrc_convert,
    convert_lrc_file,
    extract_audio,
    mux_subtitle,
    parse_lrc,
)


def test_parse_lrc_multi_timestamps_precision_and_sorting():
    content = (
        "[ti:Test Track]\n"
        "[00:10.5]Late line\n"
        "[00:01.05][00:05.123]Repeated chorus\n"
        "[00:02.00]\n"
    )
    cues = parse_lrc(content)
    assert cues == [
        (1.05, "Repeated chorus"),
        (5.123, "Repeated chorus"),
        (10.5, "Late line"),
    ]


def test_convert_lrc_file_formats_whitespace_and_duplicate_timestamps(tmp_path: Path):
    lrc = tmp_path / "track.lrc"
    lrc.write_text("[00:01.00]Line A\n[00:01.00]Line B\n", encoding="utf-8")

    out_dir = tmp_path / "subs"
    srt_path = convert_lrc_file(str(lrc), output_format=" .SRT ", output_dir=str(out_dir))
    srt_text = Path(srt_path).read_text(encoding="utf-8")
    assert Path(srt_path) == out_dir / "track.srt"
    # Duplicate start time falls back to start + 2.0s; last cue uses start + 4.0s
    assert "00:00:01,000 --> 00:00:03,000\nLine A" in srt_text
    assert "00:00:01,000 --> 00:00:05,000\nLine B" in srt_text

    with pytest.raises(ValueError, match="Unsupported subtitle format"):
        convert_lrc_file(str(lrc), output_format="ass")
    with pytest.raises(FileNotFoundError):
        convert_lrc_file(str(tmp_path / "missing.lrc"))


def test_batch_lrc_convert_skips_directories_and_respects_recursive(tmp_path: Path):
    # A directory ending with .lrc must not crash non-recursive batch conversion
    (tmp_path / "decoy.lrc").mkdir()
    (tmp_path / "root.lrc").write_text("[00:00.50]Root\n", encoding="utf-8")
    sub = tmp_path / "nested"
    sub.mkdir()
    (sub / "child.lrc").write_text("[00:01.00]Child\n", encoding="utf-8")

    non_rec = batch_lrc_convert(str(tmp_path), output_format="vtt", recursive=False)
    assert [Path(p).name for p in non_rec] == ["root.vtt"]

    rec = batch_lrc_convert(str(tmp_path), output_format="srt", recursive=True)
    assert sorted(Path(p).name for p in rec) == ["child.srt", "root.srt"]

    with pytest.raises(NotADirectoryError):
        batch_lrc_convert(str(tmp_path / "no_such_dir"))


def test_extract_audio_validates_format_and_ffmpeg_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"fake-mp4")

    with pytest.raises(FileNotFoundError):
        extract_audio(str(tmp_path / "missing.mp4"))
    with pytest.raises(ValueError, match="Unsupported audio format"):
        extract_audio(str(video), output_format="  .  ")

    captured = []

    def _ok_run(cmd, **kwargs):
        captured.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr("subprocess.run", _ok_run)
    dest = extract_audio(str(video), output_format=" .WAV ")
    assert Path(dest) == video.resolve().with_suffix(".wav")
    assert captured[0][:4] == ["ffmpeg", "-y", "-i", str(video.resolve())]

    monkeypatch.setattr(
        "subprocess.run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stderr="encode error"),
    )
    with pytest.raises(RuntimeError, match="encode error"):
        extract_audio(str(video), output_format="mp3")


def test_mux_subtitle_selects_codec_and_validates_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    video = tmp_path / "movie.mp4"
    sub = tmp_path / "movie.srt"
    video.write_bytes(b"vid")
    sub.write_text("1\n00:00:01,000 --> 00:00:02,000\nHi\n", encoding="utf-8")

    with pytest.raises(FileNotFoundError):
        mux_subtitle(str(tmp_path / "missing.mp4"), str(sub))
    with pytest.raises(FileNotFoundError):
        mux_subtitle(str(video), str(tmp_path / "missing.srt"))

    cmds = []
    monkeypatch.setattr(
        "subprocess.run",
        lambda cmd, **kw: (cmds.append(cmd), subprocess.CompletedProcess(cmd, 0))[1],
    )

    mp4_out = mux_subtitle(str(video), str(sub))
    assert Path(mp4_out).name == "movie_subtitled.mp4"
    assert "mov_text" in cmds[-1]

    mkv_out = mux_subtitle(str(video), str(sub), output_path=str(tmp_path / "out.mkv"))
    assert Path(mkv_out).name == "out.mkv"
    assert "srt" in cmds[-1]

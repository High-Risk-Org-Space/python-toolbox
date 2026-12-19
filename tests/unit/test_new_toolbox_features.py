"""Tests for duplicate finder, archive creator, checksum verifier, metadata stripper, subtitle/audio, format converter, registry, and workflow integration."""

import json
import sys
import threading
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import py7zr
from PIL import Image

from core.workflow import Workflow, WorkflowEngine
from utils.archive_creator import create_archive
from utils.checksum_verifier import compute_checksums, verify_checksum
from utils.connection_monitor import GuiDisconnectionHandler, monitor_connection, parse_targets
from utils.duplicate_finder import clean_duplicates, find_duplicates
from utils.format_converter import (
    convert_structured_text,
    regex_preview_replace,
    transform_encoding,
)
from utils.list_diff import compare_file_sets
from utils.metadata_stripper import batch_strip_metadata, inspect_metadata, strip_metadata
from utils.reminder_timer import parse_reminders, run_reminder_loop, send_desktop_notification
from utils.subtitle_audio_tool import batch_lrc_convert, convert_lrc_file
from utils.tool_registry import TOOL_REGISTRY


def test_duplicate_finder_preview_and_quarantine(tmp_path: Path):
    (tmp_path / "a.txt").write_bytes(b"hello world" * 10)
    (tmp_path / "b.txt").write_bytes(b"hello world" * 10)
    (tmp_path / "c.txt").write_bytes(b"different content" * 10)

    preview = find_duplicates(str(tmp_path))
    assert preview.scanned_files == 3
    assert len(preview.groups) == 1
    assert preview.duplicate_file_count == 1

    quarantined = clean_duplicates(str(tmp_path), mode="quarantine", keep="shortest_path")
    assert len(quarantined.groups) == 1
    assert len(quarantined.groups[0].removed_files) == 1
    assert Path(quarantined.quarantine_dir).is_dir()
    assert (tmp_path / "a.txt").exists()
    assert not (tmp_path / "b.txt").exists()


def test_duplicate_finder_cancellation(tmp_path: Path):
    (tmp_path / "a.txt").write_bytes(b"abc" * 10)
    ev = threading.Event()
    ev.set()
    report = find_duplicates(str(tmp_path), cancel_event=ev)
    assert report.cancelled is True


def test_archive_creator_zip_and_7z(tmp_path: Path):
    src_dir = tmp_path / "bundle"
    src_dir.mkdir()
    (src_dir / "note.txt").write_text("secret note", encoding="utf-8")

    zip_out = tmp_path / "out.zip"
    created_zip = create_archive(str(src_dir), output_path=str(zip_out), archive_format="zip", password="pw123")
    assert Path(created_zip).is_file()

    sz_out = tmp_path / "out.7z"
    created_7z = create_archive(str(src_dir), output_path=str(sz_out), archive_format="7z", password="pw123")
    assert Path(created_7z).is_file()


@pytest.mark.parametrize("fmt,password", [("zip", None), ("zip", "pw123"), ("7z", None)])
def test_archive_creator_cleanup_on_cancel_and_error(tmp_path: Path, fmt: str, password: str | None):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "a.txt").write_text("alpha", encoding="utf-8")
    (src_dir / "b.txt").write_text("beta", encoding="utf-8")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    dest = out_dir / f"bundle.{fmt}"

    # Mid-run cancel removes temp file and leaves no partial archive at dest
    ev = threading.Event()

    def _cancel_after_first(idx: int, total: int, msg: str) -> None:
        ev.set()

    with pytest.raises(InterruptedError):
        create_archive(
            str(src_dir),
            output_path=str(dest),
            archive_format=fmt,
            password=password,
            cancel_event=ev,
            progress_callback=_cancel_after_first,
        )

    assert not dest.exists()
    assert list(out_dir.iterdir()) == []

    # Pre-existing dest is preserved on error and temp file is removed
    dest.write_bytes(b"existing-archive")

    def _boom(idx: int, total: int, msg: str) -> None:
        raise RuntimeError("simulated write failure")

    with pytest.raises(RuntimeError, match="simulated write failure"):
        create_archive(
            str(src_dir),
            output_path=str(dest),
            archive_format=fmt,
            password=password,
            progress_callback=_boom,
        )

    assert dest.read_bytes() == b"existing-archive"
    assert [p.name for p in out_dir.iterdir()] == [dest.name]


def test_archive_creator_excludes_output_and_temp_inside_source(tmp_path: Path):
    src_dir = tmp_path / "project"
    src_dir.mkdir()
    (src_dir / "keep.txt").write_text("keep", encoding="utf-8")

    # Test zip with pre-existing output file inside source_path
    zip_dest = src_dir / "out.zip"
    zip_dest.write_bytes(b"stale-zip")
    create_archive(str(src_dir), output_path=str(zip_dest), archive_format="zip")

    with zipfile.ZipFile(zip_dest, "r") as zf:
        names = zf.namelist()
    assert names == ["project/keep.txt"]

    # Test 7z with output file inside source_path (also excludes zip_dest if we test fresh dir)
    sz_src = tmp_path / "project7z"
    sz_src.mkdir()
    (sz_src / "keep.txt").write_text("keep7z", encoding="utf-8")
    sz_dest = sz_src / "out.7z"
    sz_dest.write_bytes(b"stale-7z")
    create_archive(str(sz_src), output_path=str(sz_dest), archive_format="7z")

    with py7zr.SevenZipFile(sz_dest, "r") as szf:
        names_7z = szf.getnames()
    assert names_7z == ["project7z/keep.txt"]


def test_checksum_compute_and_verify(tmp_path: Path):
    f1 = tmp_path / "f1.bin"
    f2 = tmp_path / "f2.bin"
    f1.write_bytes(b"toolbox-checksum")
    f2.write_bytes(b"toolbox-checksum")

    digests = compute_checksums(str(f1))
    assert set(digests.keys()) == {"md5", "sha1", "sha256", "sha512"}

    res_hash = verify_checksum(str(f1), expected_hash=digests["sha256"])
    assert res_hash.matched is True
    assert res_hash.algorithm == "sha256"

    res_file = verify_checksum(str(f1), compare_file_path=str(f2))
    assert res_file.matched is True


def test_metadata_stripper_image_exif(tmp_path: Path):
    img_path = tmp_path / "photo.jpg"
    img = Image.new("RGB", (32, 32), color=(120, 150, 180))
    exif = img.getexif()
    exif[271] = "TestCameraMaker"  # Make tag
    img.save(img_path, format="JPEG", exif=exif)

    before = inspect_metadata(str(img_path))
    assert before["exif"].get("Make") == "TestCameraMaker"

    cleaned = strip_metadata(str(img_path))
    after = inspect_metadata(cleaned)
    assert after["exif"] == {}

    batch_rep = batch_strip_metadata(str(tmp_path), in_place=False)
    assert len(batch_rep.processed) >= 1
    assert batch_rep.errors == []


def test_subtitle_lrc_to_vtt_and_srt(tmp_path: Path):
    lrc = tmp_path / "song.lrc"
    lrc.write_text("[00:01.50]First line\n[00:05.00]Second line\n", encoding="utf-8")

    vtt_path = convert_lrc_file(str(lrc), output_format="vtt")
    vtt_text = Path(vtt_path).read_text(encoding="utf-8")
    assert vtt_text.startswith("WEBVTT")
    assert "00:00:01.500 --> 00:00:05.000" in vtt_text
    assert "First line" in vtt_text

    srt_outs = batch_lrc_convert(str(tmp_path), output_format="srt")
    assert len(srt_outs) == 1
    assert "00:00:01,500 --> 00:00:05,000" in Path(srt_outs[0]).read_text(encoding="utf-8")


def test_format_converter_encoding_and_regex():
    yaml_text = convert_structured_text('[{"name": "a", "val": 1}]', "json", "yaml")
    assert "name: a" in yaml_text
    csv_text = convert_structured_text(yaml_text, "yaml", "csv")
    assert "name,val" in csv_text

    encoded = transform_encoding("hello world", "base64_encode")
    assert transform_encoding(encoded, "base64_decode") == "hello world"

    rx = regex_preview_replace("Item 12, Item 34", r"\d+", "X")
    assert rx["match_count"] == 2
    assert rx["replaced_text"] == "Item X, Item X"


def test_tool_registry_and_curated_discovery():
    for expected in (
        "duplicate_finder",
        "archive_creator",
        "checksum_verifier",
        "metadata_stripper",
        "subtitle_audio_tool",
        "format_converter",
        "connection_monitor",
        "list_diff",
        "reminder_timer",
        "api_key_generator",
        "key_pair_generator",
    ):
        assert expected in TOOL_REGISTRY

    if "customtkinter" not in sys.modules:
        try:
            import customtkinter  # noqa: F401
        except ImportError:
            # Stub with real dummy base classes (same pattern as
            # tests/test_gui.py): a plain MagicMock turns BaseFrame itself
            # into a mock and swallows its methods.
            stub = MagicMock()

            class _DummyCTk:
                pass

            class _DummyCTkFrame:
                def __init__(self, parent=None, **kwargs):
                    pass

                def pack(self, **kwargs):
                    pass

                def winfo_children(self):
                    return []

                def bind(self, event, func, add=None):
                    pass

            stub.CTk = _DummyCTk
            stub.CTkFrame = _DummyCTkFrame
            stub.CTkToplevel = _DummyCTkFrame
            sys.modules["customtkinter"] = stub
    from utils.gui import BaseFrame, get_functions

    funcs = get_functions()
    names = {f["function_name"] for f in funcs}
    assert "duplicate_finder" in names
    assert "connection_monitor" in names
    assert "list_diff" in names
    assert "reminder_timer" in names
    assert "site_crawler" in names
    assert "sitemap_image_downloader" in names
    assert "site_crawler" in TOOL_REGISTRY
    assert "sitemap_image_downloader" in TOOL_REGISTRY
    assert "WP_AutoGuard" in names
    assert "workflow_manager" in names
    assert "1" not in names
    assert "Test" not in names
    assert BaseFrame._clean_dropped_path('  "/tmp/my file.zip"  ') == "/tmp/my file.zip"
    assert BaseFrame._clean_dropped_path("{/tmp/folder name}") == "/tmp/folder name"


def test_list_diff_plain_and_regex(tmp_path: Path):
    f1 = tmp_path / "list1.html"
    f2 = tmp_path / "list2.html"
    f1.write_text('<a href="https://a.example/mod1">1</a>\n<a href="https://a.example/shared">s</a>', encoding="utf-8")
    f2.write_text('<a href="https://a.example/mod2">2</a>\n<a href="https://a.example/shared">s</a>', encoding="utf-8")

    rep = compare_file_sets(directory=str(tmp_path), extension=".html", regex_pattern=r'href="([^"]+)"')
    assert rep.common_items == ["https://a.example/shared"]
    assert rep.unique_by_file[str(f1)] == ["https://a.example/mod1"]
    assert rep.missing_by_file[str(f1)] == ["https://a.example/mod2"]

    t1 = tmp_path / "a.txt"
    t2 = tmp_path / "b.txt"
    t1.write_text("alpha\nbeta\n", encoding="utf-8")
    t2.write_text("beta\ngamma\n", encoding="utf-8")
    plain_rep = compare_file_sets(file_paths=[str(t1), str(t2)])
    assert plain_rep.common_items == ["beta"]
    assert plain_rep.missing_by_file[str(t1)] == ["gamma"]


def test_reminder_timer_and_cross_platform_notify(monkeypatch):
    assert parse_reminders("Work 1, Work 2\nRelax") == ["Work 1", "Work 2", "Relax"]

    triggered = []
    count = run_reminder_loop(
        reminders="Focus, Break",
        interval_seconds=0.1,
        repeat=False,
        notify_desktop=False,
        on_trigger=triggered.append,
    )
    assert count == 2
    assert triggered == ["Focus", "Break"]

    calls = []
    monkeypatch.setattr("platform.system", lambda: "Darwin")
    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/osascript" if cmd == "osascript" else None)
    monkeypatch.setattr("subprocess.run", lambda cmd, **kw: calls.append(cmd))
    assert send_desktop_notification("Title", "Msg") is True
    assert calls[0][0] == "osascript"

    calls.clear()
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/notify-send" if cmd == "notify-send" else None)
    assert send_desktop_notification("Title", "Msg") is True
    assert calls[0][0] == "notify-send"

    calls.clear()
    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setattr("shutil.which", lambda cmd: "powershell.exe" if cmd == "powershell" else None)
    assert send_desktop_notification("Title", "Msg") is True
    assert calls[0][0] == "powershell"


def test_connection_monitor_parse_and_logging(tmp_path: Path, monkeypatch):
    assert parse_targets("1.1.1.1, 8.8.8.8\n9.9.9.9") == ["1.1.1.1", "8.8.8.8", "9.9.9.9"]
    log_path = tmp_path / "disconnect.log"

    events = []
    handler = GuiDisconnectionHandler(log_file=str(log_path), on_event=events.append)
    handler.on_status_change(False, 100.0)
    handler.on_status_change(True, 112.5, downtime=12.5)
    assert len(events) == 2
    assert "Disconnection duration: 12.50 seconds" in log_path.read_text(encoding="utf-8")

    monkeypatch.setattr("core.monitoring.PingMonitorStrategy.check", lambda self: True)
    stats = monitor_connection(targets="127.0.0.1", interval_seconds=0.2, log_file=None, max_checks=1)
    assert stats.is_healthy is True
    assert stats.total_checks == 1


def test_workflow_engine_includes_file_unlocker(tmp_path: Path):
    zpath = tmp_path / "secret.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("doc.txt", "ok")

    wf = Workflow("unlock_test")
    wf.steps = [
        {
            "name": "FileUnlocker.unlock_target",
            "params": {"target_path": "{input}", "passwords": "pw1, pw2", "extract_archives": True},
        }
    ]
    engine = WorkflowEngine(wf)
    assert "FileUnlocker" in engine.core_classes
    engine.run(str(tmp_path))

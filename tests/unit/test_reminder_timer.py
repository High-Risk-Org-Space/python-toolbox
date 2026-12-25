"""Unit tests for utils.reminder_timer edge cases and notification escaping."""

from __future__ import annotations

import subprocess
import threading

import pytest

import utils.reminder_timer as reminder_timer
from utils.reminder_timer import (
    parse_reminders,
    run_reminder_loop,
    send_desktop_notification,
)


def test_parse_reminders_variants():
    assert parse_reminders("Work, Break\nStretch") == ["Work", "Break", "Stretch"]
    assert parse_reminders(["  A  ", "", "B"]) == ["A", "B"]
    assert parse_reminders(("One", "Two")) == ["One", "Two"]
    assert parse_reminders(" , \n  ") == ["Reminder"]
    assert parse_reminders([]) == ["Reminder"]
    assert parse_reminders(None) == ["Reminder"]


def test_send_desktop_notification_darwin_escapes_backslashes_quotes_and_newlines(
    monkeypatch: pytest.MonkeyPatch,
):
    captured = []
    monkeypatch.setattr("platform.system", lambda: "Darwin")
    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/osascript" if cmd == "osascript" else None)

    def _fake_run(cmd, **kwargs):
        captured.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr("subprocess.run", _fake_run)

    ok = send_desktop_notification('Dir "C:\\temp\\"', 'Line 1\n"Quote"\\')
    assert ok is True
    assert captured[0][0] == "osascript"
    script = captured[0][2]
    assert 'display notification "Line 1 \\"Quote\\"\\\\" with title "Dir \\"C:\\\\temp\\\\\\""' == script


def test_send_desktop_notification_linux_separates_options(monkeypatch: pytest.MonkeyPatch):
    captured = []
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/notify-send" if cmd == "notify-send" else None)

    def _fake_run(cmd, **kwargs):
        captured.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr("subprocess.run", _fake_run)

    assert send_desktop_notification("-5m Break", "Stand up") is True
    assert captured[0] == ["notify-send", "--", "-5m Break", "Stand up"]


def test_send_desktop_notification_windows_escapes_single_quotes_and_newlines(
    monkeypatch: pytest.MonkeyPatch,
):
    captured = []
    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setattr("shutil.which", lambda cmd: "powershell.exe" if cmd == "powershell" else None)

    def _fake_run(cmd, **kwargs):
        captured.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr("subprocess.run", _fake_run)

    assert send_desktop_notification("Team's Alert", "Don't\nforget") is True
    ps_script = captured[0][3]
    assert "'Team''s Alert', 'Don''t forget'" in ps_script


@pytest.mark.parametrize(
    "system_name,binary",
    [
        ("Darwin", "osascript"),
        ("Linux", "notify-send"),
        ("Windows", "powershell"),
    ],
)
def test_send_desktop_notification_returns_false_on_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch, system_name: str, binary: str
):
    monkeypatch.setattr("platform.system", lambda: system_name)
    monkeypatch.setattr("shutil.which", lambda cmd: f"/bin/{binary}" if cmd == binary else None)
    monkeypatch.setattr(
        "subprocess.run",
        lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 1, stderr="failed"),
    )

    assert send_desktop_notification("Title", "Message") is False


def test_send_desktop_notification_handles_missing_binary_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("shutil.which", lambda cmd: None)
    assert send_desktop_notification("Title", "Message") is False

    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/notify-send")

    def _timeout(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, timeout=5)

    monkeypatch.setattr("subprocess.run", _timeout)
    assert send_desktop_notification("Title", "Message") is False


def test_run_reminder_loop_cancel_and_callbacks():
    # Pre-set cancel returns immediately without triggering
    cancel = threading.Event()
    cancel.set()
    triggered = []
    assert (
        run_reminder_loop(
            reminders=["A", "B"],
            interval_seconds=0.1,
            repeat=False,
            notify_desktop=False,
            cancel_event=cancel,
            on_trigger=triggered.append,
        )
        == 0
    )
    assert triggered == []

    # Repeat=True stops cleanly when cancelled from on_trigger, firing on_tick too
    cancel2 = threading.Event()
    ticks = []
    fired = []

    def _on_trigger(label: str) -> None:
        fired.append(label)
        if len(fired) >= 3:
            cancel2.set()

    count = run_reminder_loop(
        reminders=["Work", "Break"],
        interval_seconds=0.1,
        repeat=True,
        notify_desktop=False,
        cancel_event=cancel2,
        on_tick=lambda lbl, rem: ticks.append((lbl, rem)),
        on_trigger=_on_trigger,
    )
    assert count == 3
    assert fired == ["Work", "Break", "Work"]
    assert len(ticks) > 0


def test_run_reminder_loop_pause_and_resume(monkeypatch: pytest.MonkeyPatch):
    pause = threading.Event()
    pause.set()
    pause_sleeps = 0
    real_sleep = reminder_timer.time.sleep

    def _fake_sleep(secs: float) -> None:
        nonlocal pause_sleeps
        if pause.is_set():
            pause_sleeps += 1
            if pause_sleeps >= 2:
                pause.clear()
            return
        real_sleep(secs)

    monkeypatch.setattr(reminder_timer.time, "sleep", _fake_sleep)
    fired = []
    count = run_reminder_loop(
        reminders=["Step 1"],
        interval_seconds=0.1,
        repeat=False,
        notify_desktop=False,
        pause_event=pause,
        on_trigger=fired.append,
    )
    assert pause_sleeps == 2
    assert count == 1
    assert fired == ["Step 1"]

"""Cross-platform interval reminder timer with native desktop notifications."""

from __future__ import annotations

import platform
import shutil
import subprocess
import threading
import time
from typing import Callable, Iterable, List, Optional

from utils.tool_registry import register_tool

DEFAULT_PRESETS = {
    "Work / Relax": ["Work", "Relax"],
    "Work 1 / Work 2 / Relax": ["Work 1", "Work 2", "Relax"],
    "Focus / Break": ["Focus", "Short Break"],
}


def parse_reminders(raw: str | Iterable[str] | None) -> List[str]:
    """Parse comma- or newline-separated reminder labels."""
    if raw is None:
        return ["Reminder"]
    if isinstance(raw, str):
        items = [x.strip() for x in raw.replace(",", "\n").splitlines() if x.strip()]
    else:
        items = [str(x).strip() for x in raw if str(x).strip()]
    return items or ["Reminder"]


def _escape_applescript_string(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", " ")
    )


def send_desktop_notification(title: str, message: str) -> bool:
    """Send a best-effort native notification across Windows, macOS, and Linux."""
    system = platform.system().lower()
    try:
        if system == "darwin" and shutil.which("osascript"):
            safe_title = _escape_applescript_string(title)
            safe_msg = _escape_applescript_string(message)
            res = subprocess.run(
                ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
                capture_output=True,
                timeout=5,
                check=False,
            )
            return res is None or res.returncode == 0

        if system == "linux" and shutil.which("notify-send"):
            res = subprocess.run(
                ["notify-send", "--", title, message],
                capture_output=True,
                timeout=5,
                check=False,
            )
            return res is None or res.returncode == 0

        if system == "windows" and shutil.which("powershell"):
            safe_title = title.replace("'", "''").replace("\r", " ").replace("\n", " ")
            safe_msg = message.replace("'", "''").replace("\r", " ").replace("\n", " ")
            ps_script = (
                "[reflection.assembly]::loadwithpartialname('System.Windows.Forms') | Out-Null;"
                "$n = New-Object System.Windows.Forms.NotifyIcon;"
                "$n.Icon = [System.Drawing.SystemIcons]::Information;"
                "$n.Visible = $true;"
                f"$n.ShowBalloonTip(5000, '{safe_title}', '{safe_msg}', [System.Windows.Forms.ToolTipIcon]::Info)"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                timeout=5,
                check=False,
            )
            return res is None or res.returncode == 0
    except Exception:
        return False
    return False


@register_tool(
    name="reminder_timer",
    category="Workflow",
    description="Cross-platform interval reminder timer with pause/resume and desktop notifications.",
    label="Reminder Timer",
)
def run_reminder_loop(
    reminders: str | List[str] = "Work, Relax",
    interval_seconds: float = 900.0,
    repeat: bool = True,
    notify_desktop: bool = True,
    cancel_event: Optional[threading.Event] = None,
    pause_event: Optional[threading.Event] = None,
    on_tick: Optional[Callable[[str, float], None]] = None,
    on_trigger: Optional[Callable[[str], None]] = None,
) -> int:
    """Run a cancellable, pausable reminder loop; returns count of triggered reminders."""
    items = parse_reminders(reminders)
    duration = max(0.1, float(interval_seconds))
    triggered = 0

    while True:
        for label in items:
            remaining = duration
            last_ts = time.monotonic()
            while remaining > 0:
                if cancel_event and cancel_event.is_set():
                    return triggered
                now = time.monotonic()
                if pause_event and pause_event.is_set():
                    last_ts = now
                    time.sleep(0.1)
                    continue
                elapsed = now - last_ts
                last_ts = now
                remaining = max(0.0, remaining - elapsed)
                if on_tick:
                    on_tick(label, remaining)
                if remaining > 0:
                    time.sleep(min(0.25, remaining))

            if cancel_event and cancel_event.is_set():
                return triggered
            triggered += 1
            if notify_desktop:
                send_desktop_notification("Python Toolbox Reminder", label)
            if on_trigger:
                on_trigger(label)

        if not repeat:
            return triggered

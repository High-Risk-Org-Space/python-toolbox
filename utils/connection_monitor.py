"""Monitor internet connectivity via ICMP ping and record disconnection events."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from core.monitoring import (
    MajorityThresholdPolicy,
    MonitorEventHandler,
    PingMonitorStrategy,
    PollingMonitor,
)
from utils.tool_registry import register_tool

DEFAULT_TARGETS = ["8.8.8.8", "1.1.1.1", "8.8.4.4"]


@dataclass
class ConnectionStats:
    """Snapshot of connection monitor metrics."""

    is_healthy: bool = True
    total_checks: int = 0
    uptime_seconds: float = 0.0
    events: List[str] = field(default_factory=list)


class GuiDisconnectionHandler(MonitorEventHandler):
    """Logs disconnection events to a file and notifies a UI callback."""

    def __init__(
        self,
        log_file: Optional[str] = None,
        on_event: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[ConnectionStats], None]] = None,
        stop_check: Optional[Callable[[], bool]] = None,
        monitor: Optional[PollingMonitor] = None,
    ):
        self.log_file = log_file
        self.on_event = on_event
        self.on_status = on_status
        self.stop_check = stop_check
        self.monitor = monitor
        self.start_time = time.time()
        self.stats = ConnectionStats()

    def on_status_change(
        self,
        is_healthy: bool,
        transition_time: float,
        downtime: Optional[float] = None,
    ) -> None:
        if not is_healthy:
            msg = f"[DISCONNECTED] {time.ctime(transition_time)}"
        else:
            dt = int(downtime or 0)
            msg = f"[RECONNECTED] {time.ctime(transition_time)} (downtime: {dt}s)"
            if self.log_file and downtime is not None:
                log_dir = os.path.dirname(os.path.abspath(self.log_file))
                if log_dir:
                    os.makedirs(log_dir, exist_ok=True)
                with open(self.log_file, "a", encoding="utf-8") as f:
                    f.write(
                        f"Disconnection duration: {downtime:.2f} seconds, "
                        f"started at {time.ctime(transition_time - downtime)}\n"
                    )
        self.stats.events.append(msg)
        if self.on_event:
            self.on_event(msg)

    def on_check(self, is_healthy: bool, results: List[bool]) -> None:
        self.stats.is_healthy = is_healthy
        self.stats.total_checks += 1
        self.stats.uptime_seconds = time.time() - self.start_time
        if self.on_status:
            self.on_status(self.stats)
        if self.stop_check and self.stop_check() and self.monitor:
            self.monitor.stop()


def parse_targets(raw_targets: str | List[str]) -> List[str]:
    """Parse comma/newline-separated ping targets into a clean list."""
    if isinstance(raw_targets, list):
        targets = [str(t).strip() for t in raw_targets if str(t).strip()]
    else:
        targets = [t.strip() for t in raw_targets.replace(",", "\n").splitlines() if t.strip()]
    return targets or list(DEFAULT_TARGETS)


@register_tool(
    name="connection_monitor",
    category="Automation",
    description="Ping targets continuously and log disconnection events and downtime.",
    label="Connection Monitor",
)
def monitor_connection(
    targets: str | List[str] = "8.8.8.8, 1.1.1.1, 8.8.4.4",
    interval_seconds: float = 1.0,
    log_file: Optional[str] = "disconnect_log.txt",
    cancel_event: Optional[threading.Event] = None,
    on_event: Optional[Callable[[str], None]] = None,
    on_status: Optional[Callable[[ConnectionStats], None]] = None,
    max_checks: Optional[int] = None,
) -> ConnectionStats:
    """Run the polling connection monitor until cancelled or max_checks is reached."""
    target_list = parse_targets(targets)
    strategies = [PingMonitorStrategy(t) for t in target_list]
    monitor = PollingMonitor(strategies, MajorityThresholdPolicy(), interval=max(0.2, float(interval_seconds)))

    checks_done = 0

    def _should_stop() -> bool:
        nonlocal checks_done
        checks_done += 1
        if cancel_event and cancel_event.is_set():
            return True
        if max_checks is not None and checks_done >= max_checks:
            return True
        return False

    handler = GuiDisconnectionHandler(
        log_file=log_file.strip() if isinstance(log_file, str) and log_file.strip() else None,
        on_event=on_event,
        on_status=on_status,
        stop_check=_should_stop,
        monitor=monitor,
    )
    monitor.add_handler(handler)
    monitor.run()
    return handler.stats

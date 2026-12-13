"""Architectural framework for resource and status monitoring.

This module provides a generalized Polling Monitor Framework, applying the
Strategy, Composite, and Observer patterns to decouple status checking,
evaluation logic, and event handling.
"""
import time
import subprocess
import platform
import logging
import os
import urllib.request
from abc import ABC, abstractmethod
from typing import List, Callable, Optional, Dict, Any, Union

class MonitorStrategy(ABC):
    """Abstract base class for a monitoring strategy.

    A strategy is responsible for checking the status of a specific target
    (e.g., pinging an IP, checking a URL, or verifying disk space).
    """
    @abstractmethod
    def check(self) -> bool:
        """Performs the status check and returns True if healthy."""
        pass

class PingMonitorStrategy(MonitorStrategy):
    """Strategy for monitoring connectivity via ICMP ping."""
    def __init__(self, target: str, timeout: int = 1):
        self.target = target
        self.timeout = timeout
        self._param = '-n' if platform.system().lower() == 'windows' else '-c'

    def check(self) -> bool:
        sys_name = platform.system().lower()
        if sys_name == 'windows':
            command = ['ping', '-n', '1', '-w', str(self.timeout * 1000), self.target]
        elif sys_name == 'darwin':
            command = ['ping', '-c', '1', '-t', str(self.timeout), self.target]
        else:
            command = ['ping', '-c', '1', '-W', str(self.timeout), self.target]
        try:
            subprocess.check_output(command, stderr=subprocess.DEVNULL)
            return True
        except (subprocess.CalledProcessError, subprocess.SubprocessError, OSError):
            return False

class HttpMonitorStrategy(MonitorStrategy):
    """Strategy for monitoring a web resource via HTTP."""
    def __init__(self, url: str, timeout: int = 5):
        self.url = url
        self.timeout = timeout

    def check(self) -> bool:
        try:
            with urllib.request.urlopen(self.url, timeout=self.timeout) as response:
                return 200 <= response.status < 400
        except Exception:
            return False

class DiskSpaceStrategy(MonitorStrategy):
    """Strategy for monitoring free disk space."""
    def __init__(self, path: str, min_bytes: int):
        self.path = path
        self.min_bytes = min_bytes

    def check(self) -> bool:
        try:
            import shutil
            total, used, free = shutil.disk_usage(self.path)
            return free >= self.min_bytes
        except Exception:
            return False

class EvaluationPolicy(ABC):
    """Abstract base class for evaluating multiple monitor results."""
    @abstractmethod
    def evaluate(self, results: List[bool]) -> bool:
        """Evaluates a list of check results into a single status."""
        pass

class MajorityThresholdPolicy(EvaluationPolicy):
    """Policy that requires a majority of checks to pass."""
    def evaluate(self, results: List[bool]) -> bool:
        if not results:
            return True
        successes = sum(1 for r in results if r)
        return successes >= (len(results) // 2) + 1

class AnyFailurePolicy(EvaluationPolicy):
    """Policy that fails if ANY of the checks fail."""
    def evaluate(self, results: List[bool]) -> bool:
        return all(results)

class MonitorEventHandler(ABC):
    """Abstract base class for handling monitor events."""
    @abstractmethod
    def on_status_change(self, is_healthy: bool, transition_time: float, downtime: Optional[float] = None):
        """Called when the monitor status changes."""
        pass

    def on_check(self, is_healthy: bool, results: List[bool]):
        """Optional hook called after every check cycle."""
        pass

class PollingMonitor:
    """
    Generalized engine for periodic status monitoring.

    This class manages the polling loop, uses a set of strategies and an
    evaluation policy to determine health, and dispatches events to handlers.
    """
    def __init__(
        self,
        strategies: List[MonitorStrategy],
        policy: EvaluationPolicy,
        interval: float = 1.0,
        logger: Optional[logging.Logger] = None
    ):
        self.strategies = strategies
        self.policy = policy
        self.interval = interval
        self.logger = logger or logging.getLogger(__name__)
        self.handlers: List[MonitorEventHandler] = []

        self.is_running = False
        self.is_healthy = True
        self.disconnect_start = None
        self.test_count = 0
        self.start_time = None

    def add_handler(self, handler: MonitorEventHandler):
        """Adds an event handler to the monitor."""
        self.handlers.append(handler)

    def run(self, stop_condition: Optional[Callable[[], bool]] = None):
        """Starts the polling loop."""
        self.is_running = True
        self.start_time = time.time()
        start_perf = time.perf_counter()

        # 📡 Trace: Log the start of the monitoring loop with its configuration context.
        # This provides visibility into which monitor is starting and with what parameters.
        self.logger.info(
            "Polling monitor started.",
            extra={'props': {
                'interval': self.interval,
                'strategy_count': len(self.strategies),
                'policy': self.policy.__class__.__name__
            }}
        )

        try:
            while self.is_running:
                if stop_condition and stop_condition():
                    break

                self.test_count += 1
                results = [s.check() for s in self.strategies]
                currently_healthy = self.policy.evaluate(results)

                # Dispatch on_check to all handlers
                # 🛡️ Aegis: Wrap handler calls in try/except to prevent cascading failures.
                # A single failing handler (e.g., due to a network error or bug in the
                # handler logic) should not crash the entire monitoring engine.
                for handler in self.handlers:
                    try:
                        handler.on_check(currently_healthy, results)
                    except Exception as e:
                        self.logger.error("Error in monitor on_check handler: %s", e)

                # Check for status transitions
                if self.is_healthy and not currently_healthy:
                    # Transition: Healthy -> Unhealthy
                    self.is_healthy = False
                    self.disconnect_start = time.time()
                    # 📡 Trace: Log the status change to UNHEALTHY with check results context.
                    # This is high-signal telemetry that identifies exactly when and why
                    # the monitor failed.
                    self.logger.warning(
                        "Monitor status changed to UNHEALTHY",
                        extra={'props': {
                            'results': results,
                            'transition_time': self.disconnect_start
                        }}
                    )
                    for handler in self.handlers:
                        try:
                            handler.on_status_change(False, self.disconnect_start)
                        except Exception as e:
                            self.logger.error("Error in monitor on_status_change handler: %s", e)

                elif not self.is_healthy and currently_healthy:
                    # Transition: Unhealthy -> Healthy
                    self.is_healthy = True
                    reconnect_time = time.time()
                    downtime = reconnect_time - self.disconnect_start
                    # 📡 Trace: Log the status change back to HEALTHY with downtime metric.
                    # Downtime is a critical KPI for reliability monitoring.
                    self.logger.info(
                        "Monitor status changed to HEALTHY",
                        extra={'props': {
                            'reconnect_time': reconnect_time,
                            'downtime_seconds': round(downtime, 4)
                        }}
                    )
                    for handler in self.handlers:
                        try:
                            handler.on_status_change(True, reconnect_time, downtime)
                        except Exception as e:
                            self.logger.error("Error in monitor on_status_change handler: %s", e)
                    self.disconnect_start = None

                time.sleep(self.interval)
        except KeyboardInterrupt:
            self.logger.info("Monitor stopped by user.")
        finally:
            self.is_running = False
            # 📡 Trace: Log the stop of the monitoring loop with performance metrics.
            # Measuring the total duration and check count provides a high-level
            # summary of the monitoring session's activity.
            duration = time.perf_counter() - start_perf
            self.logger.info(
                "Polling monitor stopped.",
                extra={'props': {
                    'duration_seconds': round(duration, 4),
                    'total_checks': self.test_count
                }}
            )

    def stop(self):
        """Stops the polling loop."""
        self.is_running = False

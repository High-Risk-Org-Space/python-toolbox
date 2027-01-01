import os
import tempfile
import unittest
from unittest.mock import MagicMock

from utils.connection_monitor import (
    DEFAULT_TARGETS,
    GuiDisconnectionHandler,
    parse_targets,
)


class TestConnectionMonitor(unittest.TestCase):
    def test_parse_targets_string_and_list_inputs(self):
        self.assertEqual(
            parse_targets("1.1.1.1, 8.8.8.8\n9.9.9.9"),
            ["1.1.1.1", "8.8.8.8", "9.9.9.9"],
        )
        self.assertEqual(
            parse_targets([" 1.1.1.1 ", "", "8.8.8.8"]),
            ["1.1.1.1", "8.8.8.8"],
        )

    def test_parse_targets_falls_back_to_defaults_when_empty(self):
        self.assertEqual(parse_targets(""), DEFAULT_TARGETS)
        self.assertEqual(parse_targets(" , \n "), DEFAULT_TARGETS)
        self.assertEqual(parse_targets([]), DEFAULT_TARGETS)

    def test_on_status_change_reconnect_without_downtime_does_not_create_log(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            log_path = os.path.join(tmp_dir, "nested", "disconnect.log")
            events = []
            handler = GuiDisconnectionHandler(log_file=log_path, on_event=events.append)

            handler.on_status_change(True, 100.0, downtime=None)

            self.assertEqual(len(events), 1)
            self.assertIn("(downtime: 0s)", events[0])
            self.assertFalse(os.path.exists(log_path))

    def test_on_check_updates_stats_and_stops_monitor(self):
        monitor = MagicMock()
        statuses = []
        handler = GuiDisconnectionHandler(
            on_status=lambda s: statuses.append((s.is_healthy, s.total_checks)),
            stop_check=lambda: True,
            monitor=monitor,
        )

        handler.on_check(False, [False, False])

        self.assertEqual(statuses, [(False, 1)])
        self.assertFalse(handler.stats.is_healthy)
        self.assertEqual(handler.stats.total_checks, 1)
        monitor.stop.assert_called_once()


if __name__ == "__main__":
    unittest.main()

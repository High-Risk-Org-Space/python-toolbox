import unittest
from unittest.mock import MagicMock, patch
import time
from core.monitoring import (
    PollingMonitor,
    MonitorStrategy,
    EvaluationPolicy,
    MajorityThresholdPolicy,
    AnyFailurePolicy,
    MonitorEventHandler
)

class MockStrategy(MonitorStrategy):
    def __init__(self, result=True):
        self.result = result
    def check(self):
        return self.result

class TestMonitoringFramework(unittest.TestCase):
    def test_majority_policy(self):
        policy = MajorityThresholdPolicy()
        self.assertTrue(policy.evaluate([True, True, False]))
        self.assertTrue(policy.evaluate([True, True]))
        self.assertFalse(policy.evaluate([True, False, False]))
        self.assertFalse(policy.evaluate([False, False]))
        self.assertTrue(policy.evaluate([]))

    def test_any_failure_policy(self):
        policy = AnyFailurePolicy()
        self.assertTrue(policy.evaluate([True, True, True]))
        self.assertFalse(policy.evaluate([True, False, True]))
        self.assertFalse(policy.evaluate([False, False, False]))

    def test_monitor_transitions(self):
        # Setup mock strategies and handler
        s1 = MockStrategy(True)
        policy = MajorityThresholdPolicy()
        monitor = PollingMonitor([s1], policy, interval=0.1)

        handler = MagicMock(spec=MonitorEventHandler)
        monitor.add_handler(handler)

        # Run one cycle (Healthy)
        # We'll mock time.sleep to speed up and monitor.is_running to stop after 2 cycles
        with patch('time.sleep', return_value=None):
            # First cycle: Healthy
            s1.result = True

            # We'll manually trigger the loop logic for better control in tests
            # instead of running monitor.run() which is blocking

            # Cycle 1: Healthy (Initial state is healthy)
            results = [s.check() for s in monitor.strategies]
            is_healthy = monitor.policy.evaluate(results)
            self.assertTrue(is_healthy)
            # No transition expected

            # Cycle 2: Unhealthy
            s1.result = False
            results = [s.check() for s in monitor.strategies]
            currently_healthy = monitor.policy.evaluate(results)
            self.assertFalse(currently_healthy)

            # Manual transition logic check
            if monitor.is_healthy and not currently_healthy:
                monitor.is_healthy = False
                monitor.disconnect_start = 1000 # Mock time
                for h in monitor.handlers:
                    h.on_status_change(False, 1000)

            handler.on_status_change.assert_called_with(False, 1000)
            self.assertFalse(monitor.is_healthy)

            # Cycle 3: Back to Healthy
            s1.result = True
            results = [s.check() for s in monitor.strategies]
            currently_healthy = monitor.policy.evaluate(results)
            self.assertTrue(currently_healthy)

            if not monitor.is_healthy and currently_healthy:
                monitor.is_healthy = True
                reconnect_time = 1100 # Mock time
                downtime = reconnect_time - monitor.disconnect_start
                for h in monitor.handlers:
                    h.on_status_change(True, 1100, downtime)

            handler.on_status_change.assert_called_with(True, 1100, 100)
            self.assertTrue(monitor.is_healthy)

    def test_monitor_run_stop_condition(self):
        s1 = MockStrategy(True)
        policy = MajorityThresholdPolicy()
        monitor = PollingMonitor([s1], policy, interval=0.01)

        handler = MagicMock(spec=MonitorEventHandler)
        monitor.add_handler(handler)

        # Stop after 3 tests
        def stop_condition():
            return monitor.test_count >= 3

        with patch('time.sleep', return_value=None):
            monitor.run(stop_condition=stop_condition)

        self.assertEqual(monitor.test_count, 3)
        self.assertEqual(handler.on_check.call_count, 3)

    def test_monitor_resilience_to_handler_failure(self):
        s1 = MockStrategy()
        policy = MajorityThresholdPolicy()
        monitor = PollingMonitor([s1], policy, interval=0.01)

        # Failing handler
        failing_handler = MagicMock(spec=MonitorEventHandler)
        failing_handler.on_check.side_effect = Exception("Handler failed!")
        monitor.add_handler(failing_handler)

        # Successful handler (to verify it's still called)
        success_handler = MagicMock(spec=MonitorEventHandler)
        monitor.add_handler(success_handler)

        # Stop after 2 tests
        def stop_condition():
            return monitor.test_count >= 2

        with patch('time.sleep', return_value=None):
            # This should NOT raise an exception
            monitor.run(stop_condition=stop_condition)

        self.assertEqual(monitor.test_count, 2)
        # Verify that the second handler was still called despite the first one failing
        self.assertEqual(success_handler.on_check.call_count, 2)

    def test_monitor_run_skips_sleep_after_stop_in_on_check(self):
        monitor = PollingMonitor([MockStrategy(True)], MajorityThresholdPolicy(), interval=5.0)

        class StoppingHandler(MonitorEventHandler):
            def on_status_change(self, is_healthy, transition_time, downtime=None):
                pass

            def on_check(self, is_healthy, results):
                monitor.stop()

        monitor.add_handler(StoppingHandler())

        with patch('time.sleep') as mock_sleep:
            monitor.run()

        self.assertEqual(monitor.test_count, 1)
        mock_sleep.assert_not_called()

    def test_monitor_run_skips_sleep_after_stop_in_on_status_change(self):
        monitor = PollingMonitor([MockStrategy(False)], MajorityThresholdPolicy(), interval=5.0)

        class StoppingHandler(MonitorEventHandler):
            def on_status_change(self, is_healthy, transition_time, downtime=None):
                monitor.stop()

        monitor.add_handler(StoppingHandler())

        with patch('time.sleep') as mock_sleep:
            monitor.run()

        self.assertEqual(monitor.test_count, 1)
        mock_sleep.assert_not_called()

    def test_monitor_run_emits_transitions_and_downtime(self):
        strategy = MockStrategy(True)
        monitor = PollingMonitor([strategy], MajorityThresholdPolicy(), interval=1.0)
        events = []

        clock = [100.0]
        timestamps = iter([110.0, 125.5])

        class RecordingHandler(MonitorEventHandler):
            def on_check(self, is_healthy, results):
                if monitor.test_count == 1:
                    strategy.result = False
                elif monitor.test_count == 2:
                    strategy.result = True
                elif monitor.test_count == 3:
                    monitor.stop()

            def on_status_change(self, is_healthy, transition_time, downtime=None):
                events.append((is_healthy, transition_time, downtime))

        monitor.add_handler(RecordingHandler())

        def advance_clock(_interval):
            clock[0] = next(timestamps)

        # Advance the mock clock between cycles so logging's time.time() calls cannot exhaust a sequence.
        with patch('core.monitoring.time.time', side_effect=lambda: clock[0]), \
             patch('core.monitoring.time.sleep', side_effect=advance_clock):
            monitor.run()

        self.assertEqual(monitor.test_count, 3)
        self.assertTrue(monitor.is_healthy)
        self.assertIsNone(monitor.disconnect_start)
        self.assertEqual(events, [(False, 110.0, None), (True, 125.5, 15.5)])

if __name__ == '__main__':
    unittest.main()

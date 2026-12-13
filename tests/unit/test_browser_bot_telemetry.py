import unittest
from unittest.mock import MagicMock, patch, AsyncMock
import asyncio
from core.wp_autoguard.browser_bot import BrowserBot

class TestBrowserBotTelemetry(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = BrowserBot("http://example.com/wp-login.php", "admin", "password")
        self.bot.logger = MagicMock()
        self.bot.page = AsyncMock()

    async def test_action_telemetry_success(self):
        # Mock a successful async function
        mock_func = AsyncMock(return_value=None)

        await self.bot._action("TestStep", mock_func, "TargetArg", desc="TestDesc")

        # Verify START log
        self.bot.logger.info.assert_any_call(
            "START > Action: TestStep | Target: TargetArg | TestDesc",
            extra={'props': {
                'action': 'TestStep',
                'target': 'TargetArg',
                'description': 'TestDesc'
            }}
        )

        # Verify DONE log
        # We search for the call that contains "DONE" and has duration_seconds in extra props
        done_call = None
        for call in self.bot.logger.info.call_args_list:
            if "DONE" in call.args[0]:
                done_call = call
                break

        self.assertIsNotNone(done_call, "DONE log message not found")
        self.assertIn("duration_seconds", done_call.kwargs['extra']['props'])
        self.assertIsInstance(done_call.kwargs['extra']['props']['duration_seconds'], float)
        self.assertGreaterEqual(done_call.kwargs['extra']['props']['duration_seconds'], 0)

    async def test_action_telemetry_failure(self):
        # Mock a failing async function
        mock_func = AsyncMock(side_effect=Exception("Simulated Failure"))

        with self.assertRaises(Exception):
            await self.bot._action("FailStep", mock_func, "FailTarget")

        # Verify FAIL log
        fail_call = None
        for call in self.bot.logger.error.call_args_list:
            if "FAIL" in call.args[0]:
                fail_call = call
                break

        self.assertIsNotNone(fail_call, "FAIL log message not found")
        self.assertIn("duration_seconds", fail_call.kwargs['extra']['props'])
        self.assertEqual(fail_call.kwargs['extra']['props']['action'], "FailStep")
        self.assertEqual(fail_call.kwargs['extra']['props']['target'], "FailTarget")

if __name__ == "__main__":
    unittest.main()

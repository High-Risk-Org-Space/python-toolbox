import unittest
from unittest.mock import MagicMock, patch, AsyncMock
import asyncio
import os
from core.automation import ChromeManager, WebBatchStrategy, WebBatchProcessor

class TestChromeManager(unittest.TestCase):
    @patch('os.path.isfile')
    def test_find_executable(self, mock_isfile):
        # Mock finding Chrome on Windows
        mock_isfile.side_effect = lambda p: p == r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        path = ChromeManager.find_executable()
        self.assertIn("chrome.exe", path)

    @patch('os.path.isfile')
    def test_find_executable_not_found(self, mock_isfile):
        mock_isfile.return_value = False
        with self.assertRaises(FileNotFoundError):
            ChromeManager.find_executable()

    @patch('subprocess.Popen')
    def test_start_debug_instance(self, mock_popen):
        ChromeManager.start_debug_instance("/path/to/chrome", port=9222)
        mock_popen.assert_called_once()
        args = mock_popen.call_args[0][0]
        self.assertIn("--remote-debugging-port=9222", args)

    @patch('urllib.request.urlopen')
    def test_wait_for_cdp(self, mock_urlopen):
        mock_response = MagicMock()
        mock_response.read.return_value = b'{"version": "1.0"}'
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response

        result = asyncio.run(ChromeManager.wait_for_cdp("http://localhost:9222"))
        self.assertTrue(result)

class MockStrategy(WebBatchStrategy):
    async def execute(self, page, row, index):
        return f"Processed {row['id']} at index {index}"

class TestWebBatchProcessor(unittest.IsolatedAsyncioTestCase):
    @patch('core.automation.async_playwright')
    async def test_processor_run(self, mock_playwright):
        # Setup mocks
        mock_p = MagicMock()
        mock_playwright.return_value.__aenter__.return_value = mock_p

        mock_browser = AsyncMock()
        # Use AsyncMock for the method that is awaited
        mock_p.chromium.connect_over_cdp = AsyncMock(return_value=mock_browser)

        mock_context = AsyncMock()
        mock_browser.contexts = [mock_context]

        mock_page = AsyncMock()
        mock_context.pages = [mock_page]

        # Data and strategy
        data = [{"id": 1}, {"id": 2}]
        strategy = MockStrategy()
        processor = WebBatchProcessor(strategy)

        results = await processor.run(data)

        self.assertEqual(results, ["Processed 1 at index 1", "Processed 2 at index 2"])
        mock_p.chromium.connect_over_cdp.assert_called_once_with("http://127.0.0.1:9222")

    @patch('core.automation.async_playwright')
    @patch('core.automation.ChromeManager.find_executable')
    @patch('core.automation.ChromeManager.start_debug_instance')
    @patch('core.automation.ChromeManager.wait_for_cdp')
    async def test_processor_starts_chrome_if_not_running(self, mock_wait, mock_start, mock_find, mock_playwright):
        # Setup mocks
        mock_p = MagicMock()
        mock_playwright.return_value.__aenter__.return_value = mock_p

        from playwright.async_api import Error
        # First call fails, second succeeds
        mock_browser = AsyncMock()
        mock_p.chromium.connect_over_cdp = AsyncMock(side_effect=[Error("Connection failed"), mock_browser])

        mock_find.return_value = "/path/to/chrome"
        mock_wait.return_value = True

        mock_context = AsyncMock()
        mock_browser.contexts = [mock_context]
        mock_page = AsyncMock()
        mock_context.pages = [mock_page]

        data = [{"id": 1}]
        strategy = MockStrategy()
        processor = WebBatchProcessor(strategy)

        await processor.run(data)

        mock_find.assert_called_once()
        mock_start.assert_called_once()
        self.assertEqual(mock_p.chromium.connect_over_cdp.call_count, 2)

    async def test_run_resilience_to_finalize_failure(self):
        """Verify that a failure in strategy.finalize() is caught and logged."""
        mock_page = MagicMock()
        data = [{"id": 1}]

        # Create a strategy that fails in finalize
        strategy = MockStrategy()
        strategy.finalize = AsyncMock(side_effect=Exception("Web finalize failed!"))

        # Run the strategy's run method directly to test its resilience
        with patch.object(strategy.logger, 'error') as mock_log_error:
            try:
                results = await strategy.run(mock_page, data)
                self.assertEqual(results, ["Processed 1 at index 1"])
            except Exception as e:
                self.fail(f"WebBatchStrategy.run crashed due to finalize failure: {e}")

            mock_log_error.assert_called_with("Error during web strategy finalization: %s", unittest.mock.ANY)

if __name__ == '__main__':
    unittest.main()

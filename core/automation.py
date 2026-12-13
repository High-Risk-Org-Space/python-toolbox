"""Generalized Web Automation Framework using Playwright.

This module provides a reusable framework for browser-based automation tasks,
applying the Strategy and Template Method patterns to decouple the automation
engine from specific task logic.
"""

import os
import subprocess
import tempfile
import time
import urllib.request
import asyncio
import logging
import time
from typing import List, Dict, Any, Optional
from abc import ABC, abstractmethod
from playwright.async_api import async_playwright, Page, Browser, Error

class ChromeManager:
    """Handles Chrome browser discovery and lifecycle for automation."""

    @staticmethod
    def find_executable() -> str:
        """Find Chrome executable automatically across different platforms."""
        possible_paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%PROGRAMFILES(X86)%\Google\Chrome\Application\chrome.exe"),
            "/usr/bin/google-chrome",
            "/opt/google/chrome/chrome",
        ]

        for path in possible_paths:
            if os.path.isfile(path):
                return path

        raise FileNotFoundError("Chrome executable not found. Please install Chrome or specify the path manually.")

    @staticmethod
    def start_debug_instance(chrome_path: str, user_data_dir: Optional[str] = None, port: int = 9222) -> subprocess.Popen:
        """Starts a Chrome instance with remote debugging enabled."""
        if user_data_dir is None:
            user_data_dir = os.path.join(tempfile.gettempdir(), f"chrome-debug-{port}")

        cmd = [
            chrome_path,
            f"--remote-debugging-port={port}",
            "--remote-debugging-address=127.0.0.1",
            f"--user-data-dir={user_data_dir}",
            "--no-first-run",
            "--no-default-browser-check"
        ]

        return subprocess.Popen(cmd)

    @staticmethod
    async def wait_for_cdp(url: str, timeout: float = 15.0) -> bool:
        """Waits for the Chrome DevTools Protocol (CDP) endpoint to become available."""
        deadline = time.time() + timeout
        loop = asyncio.get_event_loop()
        while time.time() < deadline:
            try:
                def _check():
                    with urllib.request.urlopen(url, timeout=2) as r:
                        return r.read()
                await loop.run_in_executor(None, _check)
                return True
            except Exception:
                await asyncio.sleep(0.5)
        return False


class WebBatchStrategy(ABC):
    """
    Abstract base class for defining a web-based batch processing strategy.

    Strategies should implement `execute` for per-item logic and can optionally
    override `run` for whole-dataset operations or `finalize` for cleanup.
    """
    def __init__(self, logger: Optional[logging.Logger] = None, **kwargs):
        self.logger = logger or logging.getLogger(__name__)
        self.options = kwargs

    @abstractmethod
    async def execute(self, page: Page, row: Dict[str, Any], index: int) -> Any:
        """
        Defines the operation to be performed on a single data row.

        Args:
            page: The Playwright Page object.
            row: A dictionary representing a single row of data.
            index: The 1-based index of the row in the dataset.

        Returns:
            A result object or None.
        """
        pass

    async def run(self, page: Page, data: List[Dict[str, Any]]) -> List[Any]:
        """
        Default execution method that loops over the data.

        Strategies that need to process the whole dataset at once (e.g., for
        cross-row validation) can override this method.
        """
        results = []
        for idx, row in enumerate(data, 1):
            try:
                result = await self.execute(page, row, idx)
                if result:
                    results.append(result)
            except Exception as e:
                self.logger.error(f"Error processing row {idx}: {e}")

        try:
            # 🛡️ Aegis: Wrap finalization in try/except to prevent crashes after
            # all rows have been processed. This ensures that a failure in
            # a cleanup or concluding web operation doesn't lose the record of
            # successfully processed items.
            await self.finalize(page)
        except Exception as e:
            self.logger.error("Error during web strategy finalization: %s", e)
        return results

    async def finalize(self, page: Page) -> None:
        """Optional finalization step after all rows are processed."""
        pass


class WebBatchProcessor:
    """
    Architectural framework for executing batch web automation tasks.

    This processor handles the complexity of browser setup, connection,
    and lifecycle, delegating the specific task logic to a `WebBatchStrategy`.
    """
    def __init__(self, strategy: WebBatchStrategy, logger: Optional[logging.Logger] = None):
        self.strategy = strategy
        self.logger = logger or logging.getLogger(__name__)

    async def run(self, data: List[Dict[str, Any]], cdp_url: str = "http://127.0.0.1:9222"):
        """
        Executes the automation job.

        Args:
            data: The list of data dictionaries to process.
            cdp_url: The URL of the Chrome DevTools Protocol endpoint.
        """
        # 📡 Trace: Log the start of the web automation job.
        self.logger.info(
            "Web automation job starting.",
            extra={'props': {
                'data_size': len(data)
            }}
        )
        start_time = time.perf_counter()

        async with async_playwright() as p:
            browser = None
            try:
                browser = await p.chromium.connect_over_cdp(cdp_url)
                self.logger.info(f"Connected to existing Chrome instance at {cdp_url}")
            except Error:
                self.logger.info("No existing Chrome instance found. Starting a new one.")

            if not browser:
                try:
                    chrome_path = ChromeManager.find_executable()
                    self.logger.info(f"Found Chrome at: {chrome_path}")

                    ChromeManager.start_debug_instance(chrome_path)
                    self.logger.info("Starting Chrome with debugging enabled...")

                    version_url = f"{cdp_url}/json/version"
                    if await ChromeManager.wait_for_cdp(version_url, timeout=20.0):
                        browser = await p.chromium.connect_over_cdp(cdp_url)
                        self.logger.info("Connected to Chrome debug instance")
                    else:
                        raise ConnectionError("Failed to start or connect to Chrome debug session")
                except Exception as e:
                    self.logger.error(f"Failed to initialize browser: {e}")
                    raise

            # Reuse existing context/page if available, or create new ones
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = context.pages[0] if context.pages else await context.new_page()

            # Execute the strategy
            result = await self.strategy.run(page, data)

            # 📡 Trace: Log the completion of the web automation job with duration.
            duration = time.perf_counter() - start_time
            self.logger.info(
                "Web automation job completed.",
                extra={'props': {
                    'duration_seconds': round(duration, 4)
                }}
            )

            return result

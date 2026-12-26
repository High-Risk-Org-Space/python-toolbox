"""Automates Chrome to process or verify spreadsheet data using the Web Automation Framework."""

import csv
import asyncio
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional
from playwright.async_api import Page
from core.automation import WebBatchStrategy, WebBatchProcessor

# ⚛️ Catalyst: Generalization using the Strategy Pattern
# The complex, imperative logic of the original script has been refactored into
# swappable strategy objects. These strategies encapsulate the task-specific
# logic (processing vs. verifying), while the core automation lifecycle
# (browser setup, connection, iteration) is now handled by the reusable framework.

class RedirectProcessStrategy(WebBatchStrategy):
    """Strategy for creating redirect entries on a webpage."""

    async def execute(self, page: Page, row: Dict[str, Any], index: int) -> str:
        old_url = row["Old URL"]
        new_url = row["New URL"]
        self.logger.info(f"[{index}] Processing: {old_url} -> {new_url}")

        await page.fill('input[name="path"]', old_url)
        await page.fill('input[name="redirect_to"]', new_url)
        await page.click('button:has-text("Create")')
        
        await page.wait_for_selector('button:has-text("BACK")', timeout=10000)
        await page.click('button:has-text("BACK")')
        await page.wait_for_selector('input[name="path"]', timeout=5000)

        return f"{old_url} -> {new_url}"


class RedirectVerifyStrategy(WebBatchStrategy):
    """Strategy for verifying redirect entries on a webpage."""

    def __init__(self, logger: logging.Logger = None, **kwargs):
        super().__init__(logger, **kwargs)
        self.missing_entries = []
        self.duplicates = []
        self.csv_duplicates = []
        self.verified_count = 0
        self.total_count = 0

    async def run(self, page: Page, data: List[Dict[str, Any]]) -> List[Any]:
        """Overrides run to perform whole-dataset analysis before the loop."""
        self.total_count = len(data)
        old_urls = [row["Old URL"].strip() for row in data]
        self.csv_duplicates = [url for url in set(old_urls) if old_urls.count(url) > 1]

        if self.csv_duplicates:
            self.logger.warning(f"\nFound {len(self.csv_duplicates)} duplicate Old URLs in CSV:")
            for url in self.csv_duplicates:
                self.logger.warning(f"  {url}")

            self.logger.info(f"\nHighlighting {len(self.csv_duplicates)} duplicate URLs on page...")
            for url in self.csv_duplicates:
                try:
                    elements = await page.query_selector_all(f'text="{url}"')
                    for element in elements:
                        await element.evaluate('el => el.style.backgroundColor = "yellow"')
                except Exception:
                    pass

        self.logger.info(f"\nVerifying {len(data)} redirect entries...")
        return await super().run(page, data)

    async def execute(self, page: Page, row: Dict[str, Any], index: int) -> Optional[Dict[str, Any]]:
        old_url = row["Old URL"].strip()
        new_url = row["New URL"].strip()
        
        try:
            table_rows = await page.query_selector_all('.sg-table__row')
            matches = 0
            
            for table_row in table_rows:
                row_text = await table_row.inner_text()
                if old_url in row_text:
                    matches += 1
            
            if matches == 1:
                self.logger.info(f"✓ [{index}] {old_url}")
                self.verified_count += 1
                return {"status": "verified", "url": old_url}
            elif matches > 1:
                self.logger.warning(f"⚠️ [{index}] Duplicate ({matches}x): {old_url}")
                self.duplicates.append((old_url, new_url, matches))
            else:
                self.logger.error(f"✗ [{index}] Missing: {old_url}")
                self.missing_entries.append((old_url, new_url))
        except Exception as e:
            self.logger.error(f"[ERROR] Row {index}: {e}")
        return None

    async def finalize(self, page: Page) -> None:
        """Displays the verification summary."""
        self.logger.info(f"\n=== VERIFICATION SUMMARY ===")
        self.logger.info(f"Total entries: {self.total_count}")
        self.logger.info(f"Verified correct: {self.verified_count}")
        self.logger.info(f"Missing entries: {len(self.missing_entries)}")
        self.logger.info(f"Duplicate entries: {len(self.duplicates)}")

        if self.missing_entries:
            self.logger.error(f"\nMISSING ENTRIES:")
            for old_url, new_url in self.missing_entries:
                self.logger.error(f"  {old_url}")

        if self.duplicates:
            self.logger.warning(f"\nDUPLICATE ENTRIES:")
            for old_url, new_url, count in self.duplicates:
                self.logger.warning(f"  {old_url} ({count} times)")

        if self.verified_count == self.total_count and not self.duplicates and not self.csv_duplicates:
            self.logger.info(f"\n🎉 All entries verified successfully!")
        else:
            self.logger.warning(f"\n⚠️  {self.total_count - self.verified_count + len(self.duplicates)} entries need attention.")


async def run_automation(choice: str, csv_path: str, logger: logging.Logger):
    """Main entry point for running the automation, maintained for backward compatibility."""
    if not Path(csv_path).is_file():
        raise FileNotFoundError("CSV file does not exist.")

    with open(csv_path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        if "Old URL" not in fieldnames or "New URL" not in fieldnames:
            raise ValueError("CSV must contain 'Old URL' and 'New URL' columns.")
        data = list(reader)

    # ⚛️ Catalyst: Select the strategy based on user choice
    strategy = RedirectProcessStrategy(logger=logger) if choice == '1' else RedirectVerifyStrategy(logger=logger)

    # ⚛️ Catalyst: Execute using the generalized processor
    processor = WebBatchProcessor(strategy, logger=logger)
    await processor.run(data)

    logger.info("Chrome session kept open for reuse. Close manually if needed.")

def main_cli():
    """Command-line interface for the automation tool."""
    print("Chrome Automation Tool")
    print("1. Process redirects")
    print("2. Verify redirects")
    choice = input("Choose option (1 or 2): ").strip()

    if choice not in ['1', '2']:
        print("Invalid choice.")
        return

    csv_path = input("Enter the path to your CSV file: ").strip()

    logging.basicConfig(level=logging.INFO, format='%(message)s')
    logger = logging.getLogger(__name__)

    try:
        asyncio.run(run_automation(choice, csv_path, logger))
    except Exception as e:
        print(f"\nAn error occurred: {e}")

if __name__ == "__main__":
    main_cli()

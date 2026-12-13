# Automation Scripts

This directory contains scripts for automating browser-based tasks. While these can be run as standalone utilities, the primary tool is also integrated into the main Python Toolbox GUI application for easier access.

## Chrome Spreadsheet Autofilling (`chrome_spreadsheet_autofilling.py`)

This script automates the process of creating and verifying URL redirects in bulk by reading data from a CSV file. It interacts with a live Chrome browser session to perform its tasks, making it ideal for managing redirects on a web-based admin panel.

### Features

-   **Process Mode**: Automatically populates and submits a "create redirect" form using data from a CSV file.
-   **Verify Mode**: Checks if redirects from a CSV file exist on the page, highlighting duplicates and flagging missing entries.
-   **Debug-Friendly**: Connects to a running Chrome debug session, allowing you to monitor its progress in real-time.
-   **Auto-Setup**: Automatically finds your Chrome installation and starts a debug instance if one isn't already running.

### How It Works

The script uses the Playwright library to connect to a Chrome browser instance with its debugging port open (`--remote-debugging-port=9222`). Before running the script, you must navigate to the target webpage (e.g., the redirect management page in your CMS) in a Chrome window that the script can connect to. The script will then take control of the active tab to perform its operations.

### CSV File Requirements

Your CSV file **must** contain two columns with the exact headers:
-   `Old URL`: The source URL to redirect from.
-   `New URL`: The destination URL to redirect to.

**Example `redirects.csv`:**
```csv
Old URL,New URL
/old-page-1,/new-page-1
/old-page-2,/new-page-2
```

### Usage

The Chrome Spreadsheet Autofilling tool can be accessed in two ways:

#### Option A: GUI Mode (Recommended)
1.  Launch the main application: `python main.py`.
2.  Navigate to **Automation** → **Chrome Spreadsheet Autofilling**.
3.  Use the interface to install dependencies, select your CSV, and run the automation.

#### Option B: Standalone Mode
1.  **Setup**:
    -   Ensure you have completed the **[Manual Setup (For Contributors)](../README.md#3-manual-setup-for-contributors)** from the main project guide. This will install all necessary dependencies, including Playwright.

2.  **Navigate to the Target Page**:
    -   Open Chrome and go to the web page where you manage redirects.

3.  **Run the Script**:
    -   Open your terminal, navigate to the `automation/` directory, and run the script:
        ```bash
        python chrome_spreadsheet_autofilling.py
        ```

4.  **Follow the Prompts**:
    -   The script will ask you to choose an option (Process or Verify).
    -   It will then prompt you for the path to your CSV file.

The script will automatically find your Chrome executable, start a debugging instance if needed, and connect to it to begin the automation.

## Site Crawler with Chrome (`site_crawler.py`)

Full-site archival crawler with rate limiting, asset downloading (CSS/JS/images/media), multi-viewport screenshots (desktop/tablet/mobile), console error logging, hybrid soft-404 detection, and `.tar.xz` crawl archive versioning. Common discovery page slugs live in `automation/common_crawler_pages.json`.

- **Optional dependencies**: `selenium`, `webdriver-manager` (install via `pip install -r automation/requirements.txt` or `pip install -e ".[crawler]"`).
- **GUI**: **Automation** → **Site Crawler** (includes Start/Stop controls and cross-platform **Open Output** button).
- **CLI**: `python automation/site_crawler.py https://example.com --output-dir output/crawl [--headless]`

## Sitemap Image Downloader (`sitemap_image_downloader.py`)

Fetches website sitemaps (including sitemap indexes), provides interactive page selection, downloads images in parallel, and sorts images into `high_quality/` and `low_quality/` using Pillow checks plus optional OpenCV blur/sharpness/noise/compression analysis. Also supports local folder analysis.

- **Optional dependencies**: `opencv-python`, `numpy` for advanced OpenCV quality metrics (gracefully falls back to Pillow basic checks when not installed; install via `pip install -r automation/requirements.txt` or `pip install -e ".[vision]"`).
- **GUI**: **Automation** → **Sitemap Image Downloader**.
- **CLI**: `python automation/sitemap_image_downloader.py https://example.com` or `python standalone/run_image_downloader.py https://example.com`.

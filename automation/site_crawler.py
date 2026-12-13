"""
Site Crawler with Chrome - Full Site Archival Tool.

This automation tool crawls entire websites with the following features:
- Crawls sites using sitemap and common page discovery
- Rate limiting (max 10 pages per minute)
- Saves full pages with all assets (CSS, JS, media, external scripts)
- Takes screenshots for desktop, tablet, and mobile viewports
- Records console errors
- Hybrid soft-404 detection (control-page fingerprinting + language patterns)
- Compresses completed crawls for long-term storage (.tar.xz)
- Manages crawl versions (latest uncompressed, older compressed)
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import shutil
import signal
import sys
import tarfile
import threading
import time
import uuid
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from utils import global_variables as gv
from utils.formatter import PathFormatter, URLFormatter
from utils.tool_registry import register_tool

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

try:
    from bs4 import BeautifulSoup
except ImportError:  # pragma: no cover
    BeautifulSoup = None

try:
    from selenium import webdriver
    from selenium.common.exceptions import TimeoutException, WebDriverException
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait

    HAS_SELENIUM = True
except ImportError:
    webdriver = None
    Service = None
    Options = None
    By = None
    WebDriverWait = None
    EC = None
    TimeoutException = TimeoutError
    WebDriverException = RuntimeError
    HAS_SELENIUM = False


DEFAULT_COMMON_PAGES_PATH = Path(__file__).resolve().parent / "common_crawler_pages.json"

logger = logging.getLogger(__name__)


def setup_logging(log_dir: Optional[Path] = None) -> logging.Logger:
    """Configure rotating file + console logging for CLI crawler runs."""
    from logging.handlers import RotatingFileHandler

    target_dir = Path(log_dir) if log_dir else Path(gv.LOG_DIR) / "crawler"
    target_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = target_dir / f"crawler_{timestamp}.log"

    crawler_logger = logging.getLogger(__name__)
    crawler_logger.setLevel(logging.DEBUG)
    crawler_logger.handlers.clear()

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - [%(funcName)s:%(lineno)d] - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s - %(levelname)s - %(message)s", datefmt="%H:%M:%S")
    )

    crawler_logger.addHandler(file_handler)
    crawler_logger.addHandler(console_handler)
    crawler_logger.info("Logging initialized - Log file: %s", log_file)
    return crawler_logger


def _require_requests_and_bs4() -> None:
    if requests is None or BeautifulSoup is None:
        raise ImportError(
            "SiteCrawler requires 'requests' and 'beautifulsoup4'. "
            "Install with: pip install requests beautifulsoup4"
        )


def _require_selenium() -> None:
    if not HAS_SELENIUM:
        raise ImportError(
            "Selenium is required for Chrome site crawling. "
            "Install optional crawler dependencies with: "
            "pip install selenium webdriver-manager (or: pip install -r automation/requirements.txt)"
        )


class SiteCrawler:
    """Main site crawling automation class."""

    VIEWPORTS = {
        "desktop": {"width": 1920, "height": 1080},
        "tablet": {"width": 768, "height": 1024},
        "mobile": {"width": 375, "height": 667},
    }

    USER_AGENT = "python-unsigned-crawler"

    MAX_PAGES_PER_MINUTE = 10
    DELAY_BETWEEN_PAGES = 60.0 / MAX_PAGES_PER_MINUTE  # seconds

    NOT_FOUND_INDICATORS = (
        "404",
        "not found",
        "page not found",
        "page doesn't exist",
        "doesn't exist",
        "no encontrada",
        "nicht gefunden",
        "page introuvable",
        "error 404",
        "404 error",
        "oops",
        "page missing",
        "page not available",
        "content not found",
        "page unavailable",
        "this page doesn't exist",
        "sorry, this page",
        "can't find that page",
        "can't find this page",
        "cannot find",
        "we can't find",
        "couldn't find",
        "unable to find",
        "page you are looking for",
        "page you're looking for",
        "the page could not be found",
        "this page isn't available",
        "no such page",
        "invalid page",
        "broken link",
    )

    def __init__(
        self,
        domain: str,
        output_dir: str = "output/crawl",
        headless: bool = False,
        common_pages_path: Optional[Path] = None,
        cancel_event: Optional[threading.Event] = None,
        register_signals: bool = True,
    ):
        """
        Initialize the site crawler.

        Args:
            domain: Target domain to crawl (e.g., 'https://example.com')
            output_dir: Base directory for crawl outputs
            headless: Whether to launch Chrome in headless mode
            common_pages_path: Optional path to common pages JSON list
            cancel_event: Optional cooperative cancellation event
            register_signals: Whether to install a SIGINT handler when on main thread
        """
        logger.debug("Initializing Site Crawler for %s -> %s", domain, output_dir)

        self.domain = URLFormatter.normalize(
            domain,
            scheme="auto",
            trailing_slash=False,
            lowercase=True,
        )
        self.parsed_domain = urlparse(self.domain)
        self.headless = headless
        self.common_pages_path = Path(common_pages_path) if common_pages_path else DEFAULT_COMMON_PAGES_PATH
        self.cancel_event = cancel_event

        self.output_dir = Path(
            PathFormatter.normalize(
                output_dir,
                style="auto",
                expand_vars=True,
                expand_user=True,
            )
        )

        self.common_pages = self._load_common_pages()

        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.current_crawl_dir = self.output_dir / "current"
        self.archive_dir = self.output_dir / "archives"

        self.visited_urls: Set[str] = set()
        self.console_errors: List[Dict] = []
        self.crawl_stats: Dict = {
            "start_time": None,
            "end_time": None,
            "total_pages": 0,
            "successful_pages": 0,
            "failed_pages": 0,
            "total_assets": 0,
        }
        self.graceful_shutdown = False
        self.control_404_fingerprint: Optional[Dict] = None

        if register_signals:
            def signal_handler(sig, frame):
                logger.warning("Interrupt received (Ctrl+C) - Graceful shutdown initiated...")
                self.graceful_shutdown = True

            try:
                signal.signal(signal.SIGINT, signal_handler)
            except ValueError:
                logger.debug("Not in main thread; skipping SIGINT handler registration.")

        self._setup_directories()

        self.rp = RobotFileParser()
        self.headers = {"User-Agent": self.USER_AGENT}
        self.driver = None
        logger.info("Site Crawler initialized for %s (output: %s)", self.domain, self.output_dir)

    def _should_stop(self) -> bool:
        return self.graceful_shutdown or (
            self.cancel_event is not None and self.cancel_event.is_set()
        )

    def _setup_directories(self) -> None:
        """Setup directory structure for crawl, archiving any prior crawl."""
        if self.current_crawl_dir.exists():
            logger.info("Previous crawl directory found, archiving...")
            self._archive_previous_crawl()

        self.current_crawl_dir.mkdir(parents=True, exist_ok=True)
        self.archive_dir.mkdir(parents=True, exist_ok=True)

        (self.current_crawl_dir / "pages").mkdir(exist_ok=True)
        (self.current_crawl_dir / "assets").mkdir(exist_ok=True)
        (self.current_crawl_dir / "screenshots").mkdir(exist_ok=True)
        (self.current_crawl_dir / "logs").mkdir(exist_ok=True)

        for viewport in self.VIEWPORTS:
            (self.current_crawl_dir / "screenshots" / viewport).mkdir(exist_ok=True)

    def _archive_crawl(self, source_dir: Path, timestamp: str) -> Path:
        """Archive a crawl directory to a .tar.xz archive."""
        archive_name = f"crawl_{timestamp}.tar.xz"
        archive_path = self.archive_dir / archive_name

        if archive_path.exists():
            logger.info("Archive %s already exists, skipping creation.", archive_name)
            return archive_path

        logger.info("Archiving crawl to %s...", archive_path)
        with tarfile.open(archive_path, "w:xz") as tar:
            tar.add(source_dir, arcname=f"crawl_{timestamp}")

        archive_size_mb = archive_path.stat().st_size / (1024 * 1024)
        logger.info("Crawl archived successfully: %s (%.2f MB)", archive_path, archive_size_mb)
        return archive_path

    def _archive_previous_crawl(self) -> None:
        """Archive the previous crawl to compressed format if not already done."""
        if not self.current_crawl_dir.exists():
            return

        metadata_file = self.current_crawl_dir / "metadata.json"
        if metadata_file.exists():
            try:
                with open(metadata_file, "r", encoding="utf-8") as f:
                    metadata = json.load(f)
                    timestamp = metadata.get("timestamp", datetime.now().strftime("%Y%m%d_%H%M%S"))
            except Exception as e:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                logger.warning("Failed to read metadata, using current timestamp: %s", e)
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self._archive_crawl(self.current_crawl_dir, timestamp)
        shutil.rmtree(self.current_crawl_dir)

    def _init_chrome_driver(self) -> None:
        """Initialize Chrome WebDriver with appropriate options."""
        _require_selenium()
        logger.info("Initializing Chrome WebDriver...")

        chrome_options = Options()
        if self.headless:
            chrome_options.add_argument("--headless=new")

        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        chrome_options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
        chrome_options.add_argument(f"--user-agent={self.USER_AGENT}")

        try:
            self.driver = webdriver.Chrome(options=chrome_options)
            logger.info("Chrome WebDriver initialized successfully")
        except Exception as e:
            logger.error("Failed to initialize Chrome WebDriver: %s", e, exc_info=True)
            raise

    def _load_common_pages(self) -> List[str]:
        """Load common page slugs from bundled JSON configuration."""
        try:
            if self.common_pages_path.is_file():
                data = json.loads(self.common_pages_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return [str(item) for item in data if item]
        except Exception as e:
            logger.warning("Failed to load common pages from %s: %s", self.common_pages_path, e)
        return []

    def _generate_control_404_url(self) -> str:
        """Generate a guaranteed-invalid URL for control 404 testing."""
        unique_id = str(uuid.uuid4())
        return URLFormatter.normalize(
            f"{self.domain}/crawl-test-404-{unique_id}",
            trailing_slash=False,
        )

    def _extract_visible_text(self, html_content: str) -> str:
        """Extract visible text from HTML, removing scripts, styles, meta, and links."""
        _require_requests_and_bs4()
        try:
            soup = BeautifulSoup(html_content, "html.parser")
            for tag in soup(["script", "style", "meta", "link"]):
                tag.decompose()
            text = soup.get_text(separator=" ", strip=True)
            text = re.sub(r"\s+", " ", text)
            return text.strip()
        except Exception as e:
            logger.debug("Error extracting visible text: %s", e)
            return ""

    def _remove_dynamic_content(self, text: str) -> str:
        """Normalize timestamps, hashes, UUIDs, and session IDs for stable comparison."""
        text = re.sub(r"\d{4}-\d{2}-\d{2}", "DATE", text)
        text = re.sub(r"\d{2}:\d{2}:\d{2}", "TIME", text)
        text = re.sub(r"[a-f0-9]{32}", "HASH", text)
        text = re.sub(r"[a-f0-9\-]{36}", "UUID", text)
        text = re.sub(r"session[_-]?id[=:]\s*\S+", "SESSIONID", text, flags=re.IGNORECASE)
        return text

    def _text_similarity(self, text1: str, text2: str) -> float:
        """Calculate similarity ratio (0.0 to 1.0) between two text strings."""
        try:
            return SequenceMatcher(None, text1, text2).ratio()
        except Exception as e:
            logger.debug("Error calculating text similarity: %s", e)
            return 0.0

    def _contains_404_language(self, text: str) -> bool:
        """Check if text contains common 404 error language."""
        text_lower = text.lower()
        return any(indicator in text_lower for indicator in self.NOT_FOUND_INDICATORS)

    @classmethod
    def detect_soft_404_heuristics(cls, html_content: str, min_body_chars: int = 100) -> Tuple[bool, str]:
        """Standalone HTML heuristic check for soft 404s (title, h1/h2, short body)."""
        _require_requests_and_bs4()
        soup = BeautifulSoup(html_content, "html.parser")

        title = soup.find("title")
        if title and title.text:
            title_lower = title.text.lower().strip()
            for indicator in cls.NOT_FOUND_INDICATORS:
                if indicator in title_lower:
                    return (True, f"title_contains_{indicator}")

        for heading_tag in ("h1", "h2"):
            for heading in soup.find_all(heading_tag)[:3]:
                if heading.text:
                    heading_lower = heading.text.lower().strip()
                    for indicator in cls.NOT_FOUND_INDICATORS:
                        if indicator in heading_lower:
                            return (True, f"{heading_tag}_contains_{indicator}")

        body = soup.find("body")
        if body:
            body_text = body.get_text(strip=True)
            if len(body_text) < min_body_chars:
                return (True, f"body_too_short_{len(body_text)}")

        return (False, "valid_page")

    def _create_control_404_fingerprint(self) -> Optional[Dict]:
        """Create a fingerprint of the site's 404 page for soft-404 comparison."""
        _require_requests_and_bs4()
        logger.info("Creating control 404 fingerprint...")

        try:
            control_url = self._generate_control_404_url()
            response = requests.get(control_url, headers=self.headers, timeout=10, allow_redirects=True)

            if response.status_code in {404, 410}:
                logger.info("Site returns proper 404 status codes - no soft 404 pattern detected")
                return None

            visible_text = self._extract_visible_text(response.text)
            if not visible_text or len(visible_text) < 10:
                logger.warning("Control page has no visible text - marking indeterminate")
                return {"indeterminate": True}

            normalized_text = self._remove_dynamic_content(visible_text)
            soup = BeautifulSoup(response.text, "html.parser")
            title = soup.find("title")
            title_text = title.text if title else ""

            return {
                "url": control_url,
                "status_code": response.status_code,
                "text": normalized_text,
                "text_length": len(normalized_text),
                "title": title_text,
                "has_404_language": self._contains_404_language(visible_text),
                "raw_text": visible_text[:500],
            }
        except Exception as e:
            logger.error("Failed to create control 404 fingerprint: %s", e)
            return {"error": str(e)}

    def _is_soft_404(
        self,
        url: str,
        html_content: Optional[str] = None,
        response_status: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """
        Hybrid soft 404 detection using control-based comparison + pattern matching.

        Returns:
            Tuple of (is_soft_404: bool, reason: str)
        """
        _require_requests_and_bs4()
        try:
            if self.control_404_fingerprint is None:
                self.control_404_fingerprint = self._create_control_404_fingerprint()

            if self.control_404_fingerprint is None:
                if response_status and response_status in {404, 410}:
                    return (True, "true_404_status")
                return (False, "site_behaves_correctly")

            if self.control_404_fingerprint.get("indeterminate") or self.control_404_fingerprint.get("error"):
                if html_content:
                    visible_text = self._extract_visible_text(html_content)
                    if self._contains_404_language(visible_text):
                        return (True, "pattern_match_fallback")
                return (False, "no_pattern_match")

            if html_content is None:
                try:
                    response = requests.get(url, headers=self.headers, timeout=10)
                    response_status = response.status_code
                    html_content = response.text
                except Exception as e:
                    logger.debug("Failed to fetch URL %s: %s", url, e)
                    return (True, "fetch_error")

            if response_status and response_status in {404, 410}:
                return (True, "true_404_status")

            page_text = self._extract_visible_text(html_content)
            if not page_text:
                return (True, "empty_page")

            normalized_page_text = self._remove_dynamic_content(page_text)
            control_text = self.control_404_fingerprint["text"]

            page_length = len(normalized_page_text)
            control_length = self.control_404_fingerprint["text_length"]
            length_diff = abs(page_length - control_length)

            if length_diff < 100:
                similarity = self._text_similarity(normalized_page_text, control_text)
                if similarity >= 0.95:
                    return (True, f"high_similarity_{similarity:.3f}")
                if similarity >= 0.85:
                    return (True, f"strong_similarity_{similarity:.3f}")
                if similarity >= 0.75 and self._contains_404_language(page_text):
                    return (True, f"medium_similarity_with_pattern_{similarity:.3f}")

            if self._contains_404_language(page_text):
                similarity = self._text_similarity(normalized_page_text, control_text)
                if similarity >= 0.60:
                    return (True, f"pattern_with_similarity_{similarity:.3f}")
                if length_diff < 200:
                    return (True, "pattern_with_similar_length")

            return (False, "valid_page")
        except Exception as e:
            logger.debug("Error in soft 404 detection: %s", e)
            return (False, "error")

    def _check_common_pages(self) -> Set[str]:
        """Probe common page slugs and filter out soft-404 responses."""
        _require_requests_and_bs4()
        found_urls: Set[str] = set()
        logger.info("Checking for %d common pages...", len(self.common_pages))

        for page in self.common_pages:
            if self._should_stop():
                break

            url = URLFormatter.normalize(f"{self.domain}/{page}/", trailing_slash=True)
            url_no_slash = URLFormatter.normalize(f"{self.domain}/{page}", trailing_slash=False)

            for target_url in (url, url_no_slash):
                try:
                    response = requests.get(target_url, headers=self.headers, timeout=10, allow_redirects=True)
                    if response.status_code == 200:
                        is_404, reason = self._is_soft_404(target_url, response.text, response.status_code)
                        if is_404:
                            logger.debug("Skipping soft 404 (%s): %s", reason, target_url)
                            break

                        normalized_url = URLFormatter.normalize(
                            target_url,
                            scheme="auto",
                            trailing_slash=False,
                            lowercase=True,
                        )
                        logger.info("Found valid page (%s): %s", reason, normalized_url)
                        found_urls.add(normalized_url)
                        break
                except requests.RequestException as e:
                    logger.debug("Request failed for %s: %s", target_url, e)
                    continue

        logger.info("Found %d common pages", len(found_urls))
        return found_urls

    def _discover_urls(self) -> List[str]:
        """Discover URLs to crawl using sitemap, common pages, and robots.txt filtering."""
        _require_requests_and_bs4()
        logger.info("Starting URL discovery...")
        all_urls: Set[str] = set()

        sitemap_urls = [
            URLFormatter.normalize(f"{self.domain}/sitemap.xml"),
            URLFormatter.normalize(f"{self.domain}/sitemap_index.xml"),
            URLFormatter.normalize(f"{self.domain}/sitemap-index.xml"),
        ]

        sitemap_found = False
        for sitemap_url in sitemap_urls:
            try:
                response = requests.get(sitemap_url, headers=self.headers, timeout=10)
                if response.status_code == 200:
                    logger.info("Found sitemap at: %s", sitemap_url)
                    urls = self._parse_sitemap(response.content)
                    normalized_urls = {
                        URLFormatter.normalize(url, scheme="auto", trailing_slash=False, lowercase=True)
                        for url in urls
                    }
                    all_urls.update(normalized_urls)
                    sitemap_found = True
                    break
            except requests.RequestException as e:
                logger.debug("Could not fetch %s: %s", sitemap_url, e)

        if not sitemap_found:
            logger.warning("No sitemap found, adding homepage only")
            all_urls.add(URLFormatter.normalize(self.domain, trailing_slash=False))

        common_urls = self._check_common_pages()
        if common_urls:
            all_urls.update(common_urls)

        if not all_urls:
            all_urls.add(URLFormatter.normalize(self.domain, trailing_slash=False))

        allowed_urls = []
        blocked_count = 0
        for url in all_urls:
            normalized_url = URLFormatter.normalize(url, scheme="auto", trailing_slash=False, lowercase=True)
            if self.rp.can_fetch(self.USER_AGENT, normalized_url):
                allowed_urls.append(normalized_url)
            else:
                blocked_count += 1
                logger.debug("Blocked by robots.txt: %s", normalized_url)

        if blocked_count > 0:
            logger.warning("Blocked %d URLs by robots.txt", blocked_count)

        unique_urls = sorted(set(allowed_urls))
        logger.info("URL discovery complete: %d URLs to crawl", len(unique_urls))
        return unique_urls

    def _parse_sitemap(self, content: bytes) -> List[str]:
        """Parse sitemap XML content (including nested sitemap indexes)."""
        urls: List[str] = []
        try:
            root = ElementTree.fromstring(content)

            for sitemap in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}sitemap"):
                loc = sitemap.find("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
                if loc is not None and loc.text and requests is not None:
                    try:
                        response = requests.get(loc.text, headers=self.headers, timeout=10)
                        if response.status_code == 200:
                            urls.extend(self._parse_sitemap(response.content))
                    except requests.RequestException as e:
                        logger.warning("Failed to fetch nested sitemap %s: %s", loc.text, e)

            for url_elem in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}url"):
                loc = url_elem.find("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
                if loc is not None and loc.text:
                    urls.append(loc.text)
        except ElementTree.ParseError as e:
            logger.error("Failed to parse sitemap XML: %s", e)

        return urls

    def _sanitize_filename(self, url: str) -> str:
        """Convert a URL into a safe filesystem filename."""
        normalized_url = URLFormatter.normalize(url, scheme="auto", trailing_slash=False)
        parsed = urlparse(normalized_url)
        path = parsed.path.strip("/") or "index"
        safe_name = re.sub(r'[<>:"/\\|?*]', "_", path)

        if parsed.query:
            safe_query = re.sub(r'[<>:"/\\|?*]', "_", parsed.query.replace("=", "-").replace("&", "_"))
            safe_name += "_" + safe_query

        return safe_name[:200]

    def _save_page_source(self, url: str, source: str) -> str:
        """Save page HTML source."""
        filename = self._sanitize_filename(url) + ".html"
        filepath = self.current_crawl_dir / "pages" / filename
        try:
            filepath.write_text(source, encoding="utf-8")
            return str(filepath)
        except Exception as e:
            logger.error("Failed to save page source for %s: %s", url, e)
            return ""

    def _download_asset(self, asset_url: str, asset_type: str) -> Optional[str]:
        """Download and save an asset (CSS, JS, image, media)."""
        _require_requests_and_bs4()
        try:
            response = requests.get(asset_url, headers=self.headers, timeout=10, stream=True)
            if response.status_code == 200:
                asset_dir = self.current_crawl_dir / "assets" / asset_type
                asset_dir.mkdir(exist_ok=True)

                parsed = urlparse(asset_url)
                filename = Path(parsed.path).name or "asset"
                filename = re.sub(r'[<>:"/\\|?*]', "_", filename)
                url_hash = hashlib.md5(asset_url.encode()).hexdigest()[:8]
                filepath = asset_dir / f"{url_hash}_{filename}"

                with open(filepath, "wb") as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        f.write(chunk)

                self.crawl_stats["total_assets"] += 1
                return str(filepath)
        except Exception as e:
            logger.debug("Failed to download %s asset %s: %s", asset_type, asset_url, e)
        return None

    def _extract_and_save_assets(self, url: str, source: str) -> None:
        """Extract and download CSS, JS, images, inline backgrounds, and videos."""
        _require_requests_and_bs4()
        soup = BeautifulSoup(source, "html.parser")
        asset_counts = {"css": 0, "js": 0, "img": 0, "media": 0}

        for link in soup.find_all("link", rel="stylesheet"):
            href = link.get("href")
            if href and self._download_asset(urljoin(url, href), "css"):
                asset_counts["css"] += 1

        for script in soup.find_all("script", src=True):
            src = script.get("src")
            if src and self._download_asset(urljoin(url, src), "js"):
                asset_counts["js"] += 1

        for img in soup.find_all("img", src=True):
            src = img.get("src")
            if src and self._download_asset(urljoin(url, src), "img"):
                asset_counts["img"] += 1

        for element in soup.find_all(style=True):
            style = element.get("style", "")
            if "url(" in style:
                for bg_url in re.findall(r'url\(["\']?([^"\'()]+)["\']?\)', style):
                    if self._download_asset(urljoin(url, bg_url), "img"):
                        asset_counts["img"] += 1

        for video in soup.find_all("video"):
            src = video.get("src")
            if src and self._download_asset(urljoin(url, src), "media"):
                asset_counts["media"] += 1
            for src_tag in video.find_all("source"):
                s = src_tag.get("src")
                if s and self._download_asset(urljoin(url, s), "media"):
                    asset_counts["media"] += 1

        total = sum(asset_counts.values())
        logger.info(
            "Assets saved: %d total (CSS: %d, JS: %d, IMG: %d, Media: %d)",
            total,
            asset_counts["css"],
            asset_counts["js"],
            asset_counts["img"],
            asset_counts["media"],
        )

    def _take_screenshots(self, url: str) -> None:
        """Take full-page screenshots across desktop, tablet, and mobile viewports."""
        filename_base = self._sanitize_filename(url)

        for viewport_name, dimensions in self.VIEWPORTS.items():
            try:
                self.driver.set_window_size(dimensions["width"], dimensions["height"])
                time.sleep(1)

                total_height = self.driver.execute_script(
                    "return Math.max(document.body.scrollHeight, document.body.offsetHeight, "
                    "document.documentElement.clientHeight, document.documentElement.scrollHeight, "
                    "document.documentElement.offsetHeight)"
                )

                current_scroll = 0
                while current_scroll < total_height:
                    current_scroll += dimensions["height"]
                    self.driver.execute_script(f"window.scrollTo(0, {current_scroll});")
                    time.sleep(0.5)
                    new_height = self.driver.execute_script(
                        "return Math.max(document.body.scrollHeight, document.body.offsetHeight, "
                        "document.documentElement.clientHeight, document.documentElement.scrollHeight, "
                        "document.documentElement.offsetHeight)"
                    )
                    if new_height > total_height:
                        total_height = new_height

                self.driver.execute_script("window.scrollTo(0, 0);")
                time.sleep(1)

                screenshot_path = self.current_crawl_dir / "screenshots" / viewport_name / f"{filename_base}.png"
                try:
                    metrics = self.driver.execute_cdp_cmd("Page.getLayoutMetrics", {})
                    content_width = metrics["contentSize"]["width"]
                    content_height = metrics["contentSize"]["height"]
                    result = self.driver.execute_cdp_cmd(
                        "Page.captureScreenshot",
                        {
                            "format": "png",
                            "captureBeyondViewport": True,
                            "clip": {
                                "width": content_width,
                                "height": content_height,
                                "x": 0,
                                "y": 0,
                                "scale": 1,
                            },
                        },
                    )
                    screenshot_path.write_bytes(base64.b64decode(result["data"]))
                except Exception as cdp_error:
                    logger.warning("CDP screenshot failed (%s); falling back to window resize.", cdp_error)
                    final_height = min(total_height, 20000)
                    self.driver.set_window_size(dimensions["width"], final_height + 100)
                    time.sleep(1)
                    self.driver.save_screenshot(str(screenshot_path))
            except Exception as e:
                logger.error("Failed to take %s screenshot for %s: %s", viewport_name, url, e)
                try:
                    self.driver.set_window_size(dimensions["width"], dimensions["height"])
                except Exception:
                    pass

    def _collect_console_errors(self, url: str) -> None:
        """Collect SEVERE browser console errors from the page."""
        try:
            logs = self.driver.get_log("browser")
            severe_errors = 0
            for entry in logs:
                if entry.get("level") == "SEVERE":
                    self.console_errors.append(
                        {
                            "url": url,
                            "timestamp": datetime.now().isoformat(),
                            "message": entry.get("message", ""),
                            "level": entry.get("level", ""),
                            "source": entry.get("source", ""),
                        }
                    )
                    severe_errors += 1
            if severe_errors > 0:
                logger.warning("Found %d console errors on %s", severe_errors, url)
        except Exception as e:
            logger.debug("Could not collect console logs for %s: %s", url, e)

    def _perform_lazy_load_scroll(self) -> None:
        """Scroll the page to trigger lazy loading of content."""
        try:
            self.driver.set_window_size(1920, 1080)
            total_height = self.driver.execute_script(
                "return Math.max(document.body.scrollHeight, document.body.offsetHeight, "
                "document.documentElement.clientHeight, document.documentElement.scrollHeight, "
                "document.documentElement.offsetHeight)"
            )
            viewport_height = self.driver.execute_script("return window.innerHeight") or 1080

            current_scroll = 0
            while current_scroll < total_height:
                current_scroll += viewport_height
                self.driver.execute_script(f"window.scrollTo(0, {current_scroll});")
                time.sleep(0.5)
                new_total_height = self.driver.execute_script(
                    "return Math.max(document.body.scrollHeight, document.body.offsetHeight, "
                    "document.documentElement.clientHeight, document.documentElement.scrollHeight, "
                    "document.documentElement.offsetHeight)"
                )
                if new_total_height > total_height:
                    total_height = new_total_height

            self.driver.execute_script("window.scrollTo(0, 0);")
            time.sleep(1)
        except Exception as e:
            logger.warning("Error performing lazy load scroll: %s", e)

    def _crawl_page(self, url: str) -> None:
        """Crawl a single page, saving HTML, assets, screenshots, and console errors."""
        if url in self.visited_urls:
            return

        logger.info("Crawling: %s", url)
        page_start_time = time.time()
        self.visited_urls.add(url)

        try:
            self.driver.get(url)
            WebDriverWait(self.driver, 10).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            time.sleep(2)

            self._perform_lazy_load_scroll()
            source = self.driver.page_source

            self._save_page_source(url, source)
            self._extract_and_save_assets(url, source)
            self._take_screenshots(url)
            self._collect_console_errors(url)

            self.crawl_stats["successful_pages"] += 1
            logger.info("Page crawled successfully in %.2fs", time.time() - page_start_time)
        except TimeoutException:
            logger.error("Timeout loading page after %.2fs: %s", time.time() - page_start_time, url)
            self.crawl_stats["failed_pages"] += 1
        except WebDriverException as e:
            logger.error("WebDriver error on %s: %s", url, e)
            self.crawl_stats["failed_pages"] += 1
        except Exception as e:
            logger.error("Unexpected error crawling %s: %s", url, e, exc_info=True)
            self.crawl_stats["failed_pages"] += 1
        finally:
            self.crawl_stats["total_pages"] += 1

    def _save_metadata(self) -> None:
        """Save crawl metadata JSON."""
        metadata = {
            "domain": self.domain,
            "timestamp": self.timestamp,
            "stats": self.crawl_stats,
            "total_urls": len(self.visited_urls),
            "viewport_configs": self.VIEWPORTS,
        }
        metadata_path = self.current_crawl_dir / "metadata.json"
        metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    def _save_console_errors(self) -> None:
        """Save console errors log JSON."""
        if self.console_errors:
            errors_path = self.current_crawl_dir / "logs" / "console_errors.json"
            errors_path.write_text(json.dumps(self.console_errors, indent=2), encoding="utf-8")

    def _rate_limit_wait(self) -> None:
        """Wait DELAY_BETWEEN_PAGES seconds while remaining responsive to stop requests."""
        if self.cancel_event is not None:
            self.cancel_event.wait(timeout=self.DELAY_BETWEEN_PAGES)
            return

        deadline = time.time() + self.DELAY_BETWEEN_PAGES
        while time.time() < deadline and not self._should_stop():
            time.sleep(min(0.25, max(0.0, deadline - time.time())))

    def crawl(self) -> Dict:
        """Execute full site crawl and archive the results."""
        _require_requests_and_bs4()
        _require_selenium()

        logger.info("STARTING CRAWL OF %s", self.domain)
        self.crawl_stats["start_time"] = datetime.now().isoformat()

        try:
            self._init_chrome_driver()

            robots_url = urljoin(self.domain + "/", "robots.txt")
            self.rp.set_url(robots_url)
            try:
                self.rp.read()
            except Exception as e:
                logger.warning("Could not read robots.txt (%s); assuming all allowed.", e)
                self.rp.allow_all = True

            urls = self._discover_urls()
            if not urls:
                logger.error("No URLs to crawl. Exiting.")
                return self.crawl_stats

            for i, url in enumerate(urls, 1):
                if self._should_stop():
                    logger.warning("Stopping crawl at page %d/%d", i, len(urls))
                    break

                logger.info("[Page %d/%d] Processing: %s", i, len(urls), url)
                self._crawl_page(url)

                if i < len(urls) and not self._should_stop():
                    self._rate_limit_wait()

            self._save_metadata()
            self._save_console_errors()
            self._archive_crawl(self.current_crawl_dir, self.timestamp)
            self.crawl_stats["end_time"] = datetime.now().isoformat()
            return self.crawl_stats
        finally:
            if self.driver:
                try:
                    self.driver.quit()
                except Exception as e:
                    logger.error("Error closing Chrome WebDriver: %s", e)


@register_tool(
    name="site_crawler",
    category="Automation",
    description="Crawl entire websites with Chrome, save pages/assets, capture multi-viewport screenshots, and archive crawls.",
    label="Site Crawler",
)
def run_site_crawler(
    domain: str,
    output_dir: str = "output/crawl",
    headless: bool = False,
) -> Dict:
    """Run the Site Crawler archival tool against a target domain."""
    crawler = SiteCrawler(domain=domain, output_dir=output_dir, headless=headless)
    return crawler.crawl()


def main() -> int:
    """CLI entry point for Site Crawler."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Site Crawler - Full site archival with Chrome automation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("domain", help="Domain to crawl (e.g., https://example.com)")
    parser.add_argument(
        "--output-dir",
        default="output/crawl",
        help="Output directory for crawl data (default: output/crawl)",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run Chrome in headless mode",
    )

    args = parser.parse_args()
    setup_logging()

    if not args.domain.startswith(("http://", "https://")):
        logger.error("Domain must start with http:// or https://")
        return 1

    crawler = SiteCrawler(domain=args.domain, output_dir=args.output_dir, headless=args.headless)
    try:
        crawler.crawl()
        return 0
    except Exception as e:
        logger.error("Crawl failed: %s", e)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

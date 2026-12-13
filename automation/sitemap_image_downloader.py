"""
Sitemap Image Downloader - Interactive Image Extraction & Quality Analysis Tool.

This tool automatically:
- Fetches and parses website sitemaps (including sitemap indexes)
- Provides an interactive checkbox UI for page selection
- Crawls selected pages to detect all images (<img>, <picture>, CSS backgrounds)
- Downloads detected images in parallel
- Analyzes image quality (basic Pillow checks + optional OpenCV advanced metrics)
  and separates results into high_quality/ and low_quality/ directories.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree

from PIL import Image, ImageStat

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
    import cv2
    import numpy as np

    HAS_OPENCV = True
except ImportError:
    cv2 = None
    np = None
    HAS_OPENCV = False


logger = logging.getLogger(__name__)


def setup_logging(log_dir: Optional[Path] = None) -> logging.Logger:
    """Configure rotating file + console logging for CLI runs."""
    from logging.handlers import RotatingFileHandler

    target_dir = Path(log_dir) if log_dir else Path(gv.LOG_DIR) / "image_downloader"
    target_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = target_dir / f"image_downloader_{timestamp}.log"

    dl_logger = logging.getLogger(__name__)
    dl_logger.setLevel(logging.DEBUG)
    dl_logger.handlers.clear()

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s - %(levelname)s - [%(funcName)s:%(lineno)d] - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s - %(levelname)s - %(message)s", datefmt="%H:%M:%S")
    )

    dl_logger.addHandler(file_handler)
    dl_logger.addHandler(console_handler)
    dl_logger.info("Logging initialized - Log file: %s", log_file)
    return dl_logger


def _require_requests_and_bs4() -> None:
    if requests is None or BeautifulSoup is None:
        raise ImportError(
            "SitemapImageDownloader requires 'requests' and 'beautifulsoup4'. "
            "Install with: pip install requests beautifulsoup4"
        )


def _require_opencv() -> None:
    if not HAS_OPENCV:
        raise ImportError(
            "OpenCV (opencv-python) and numpy are required for advanced image quality metrics. "
            "Install optional vision dependencies with: pip install opencv-python numpy"
        )


class ImageQualityAnalyzer:
    """
    Image quality analyzer with optional OpenCV advanced metrics and Pillow fallback.

    Basic checks (always available via Pillow):
    - Resolution (< 300x300 px)
    - File size (< 5KB or > 10MB)
    - Extreme aspect ratios (< 0.2 or > 5.0)
    - Contrast & brightness statistics

    Advanced OpenCV metrics (when opencv-python + numpy are installed):
    - Blur detection (Laplacian variance)
    - Sharpness (Sobel edge magnitude)
    - Noise estimation (median filter residual)
    - JPEG blockiness / compression artifacts
    """

    MIN_RESOLUTION = 300
    MIN_FILE_SIZE = 5 * 1024
    MAX_FILE_SIZE = 10 * 1024 * 1024
    MIN_ASPECT_RATIO = 0.2
    MAX_ASPECT_RATIO = 5.0

    MIN_BLUR_SCORE = 100.0
    MIN_SHARPNESS_SCORE = 0.1
    MAX_NOISE_LEVEL = 25.0
    MIN_CONTRAST = 30.0
    MIN_BRIGHTNESS = 20
    MAX_BRIGHTNESS = 235

    @staticmethod
    def calculate_blur_score(image_bgr) -> float:
        """Calculate blur score using Laplacian variance (higher = sharper)."""
        _require_opencv()
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        return float(laplacian.var())

    @staticmethod
    def calculate_sharpness(image_bgr) -> float:
        """Calculate sharpness using Sobel edge detection (0-1, higher = sharper)."""
        _require_opencv()
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        sobelx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        sobely = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        magnitude = np.sqrt(sobelx**2 + sobely**2)
        return float(magnitude.mean() / 255.0)

    @staticmethod
    def estimate_noise(image_bgr) -> float:
        """Estimate noise level via median filter difference standard deviation."""
        _require_opencv()
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        median = cv2.medianBlur(gray, 5)
        noise = cv2.absdiff(gray, median)
        return float(noise.std())

    @staticmethod
    def calculate_contrast(image_bgr) -> float:
        """Calculate image contrast (pixel intensity standard deviation)."""
        _require_opencv()
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        return float(gray.std())

    @staticmethod
    def calculate_brightness(image_bgr) -> Tuple[float, float]:
        """Calculate image brightness statistics (mean, std)."""
        _require_opencv()
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        return float(gray.mean()), float(gray.std())

    @staticmethod
    def detect_compression_artifacts(image_bgr) -> float:
        """Detect JPEG 8x8 blockiness artifacts (vectorized)."""
        _require_opencv()
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape
        if h < 16 or w < 16:
            return 0.0

        gray_i16 = gray.astype(np.int16)
        h_rows = np.arange(8, h - 8, 8)
        v_cols = np.arange(8, w - 8, 8)
        if h_rows.size == 0 or v_cols.size == 0:
            return 0.0

        h_diffs = np.abs(gray_i16[h_rows, :] - gray_i16[h_rows - 1, :])
        v_diffs = np.abs(gray_i16[:, v_cols] - gray_i16[:, v_cols - 1])
        return float((h_diffs.mean() + v_diffs.mean()) / 2.0)

    @staticmethod
    def analyze_image(image_path: Path, file_size: int, settings: Optional[Dict] = None) -> Dict:
        """
        Analyze image quality using Pillow basic checks and optional OpenCV metrics.

        Args:
            image_path: Path to image file
            file_size: File size in bytes
            settings: Optional threshold overrides

        Returns:
            Dict with quality analysis results
        """
        image_path = Path(image_path)
        result: Dict = {
            "is_low_quality": False,
            "issues": [],
            "quality_score": 100.0,
            "metrics": {},
            "width": None,
            "height": None,
            "format": None,
            "file_size": file_size,
            "aspect_ratio": None,
        }

        try:
            if image_path.suffix.lower() == ".svg":
                result["format"] = "SVG"
                result["is_low_quality"] = False
                result["quality_score"] = 100.0
                result["metrics"]["type"] = "Vector Graphics"
                return result

            with Image.open(image_path) as img:
                result["width"] = img.width
                result["height"] = img.height
                result["format"] = img.format
                if img.height > 0:
                    result["aspect_ratio"] = img.width / img.height

                gray_stat = ImageStat.Stat(img.convert("L"))
                pil_brightness = float(gray_stat.mean[0])
                pil_contrast = float(gray_stat.stddev[0])

            st = settings or {}
            min_res = st.get("min_resolution", ImageQualityAnalyzer.MIN_RESOLUTION)
            min_size = st.get("min_file_size", ImageQualityAnalyzer.MIN_FILE_SIZE)
            max_size = st.get("max_file_size", ImageQualityAnalyzer.MAX_FILE_SIZE)
            min_ar = st.get("min_aspect_ratio", ImageQualityAnalyzer.MIN_ASPECT_RATIO)
            max_ar = st.get("max_aspect_ratio", ImageQualityAnalyzer.MAX_ASPECT_RATIO)

            min_blur = st.get("min_blur_score", ImageQualityAnalyzer.MIN_BLUR_SCORE)
            min_sharp = st.get("min_sharpness_score", ImageQualityAnalyzer.MIN_SHARPNESS_SCORE)
            max_noise = st.get("max_noise_level", ImageQualityAnalyzer.MAX_NOISE_LEVEL)
            min_contrast = st.get("min_contrast", ImageQualityAnalyzer.MIN_CONTRAST)
            min_bright = st.get("min_brightness", ImageQualityAnalyzer.MIN_BRIGHTNESS)
            max_bright = st.get("max_brightness", ImageQualityAnalyzer.MAX_BRIGHTNESS)

            quality_score = 100.0

            # 1. Basic checks (always run via Pillow)
            if result["width"] < min_res or result["height"] < min_res:
                result["issues"].append(f"Low resolution: {result['width']}x{result['height']}")
                quality_score -= 30

            if file_size < min_size:
                result["issues"].append(f"File too small: {file_size} bytes")
                quality_score -= 20
            elif file_size > max_size:
                result["issues"].append(f"File too large: {file_size / (1024 * 1024):.2f} MB")
                quality_score -= 10

            if result["aspect_ratio"] is not None:
                if result["aspect_ratio"] < min_ar:
                    result["issues"].append(
                        f"Extreme aspect ratio: {result['aspect_ratio']:.2f} (too narrow)"
                    )
                    quality_score -= 15
                elif result["aspect_ratio"] > max_ar:
                    result["issues"].append(
                        f"Extreme aspect ratio: {result['aspect_ratio']:.2f} (too wide)"
                    )
                    quality_score -= 15

            # 2. Advanced OpenCV metrics (or graceful Pillow fallback)
            if HAS_OPENCV:
                result["metrics"]["opencv_available"] = True
                image_bgr = cv2.imread(str(image_path))
                if image_bgr is None:
                    if result["format"] in ("GIF", "WEBP"):
                        result["metrics"]["note"] = f"Skipped OpenCV analysis for {result['format']}"
                        result["quality_score"] = max(0.0, min(100.0, quality_score))
                        if result["quality_score"] < 50.0 or len(result["issues"]) >= 3:
                            result["is_low_quality"] = True
                        return result

                    result["is_low_quality"] = True
                    result["issues"].append("Failed to read image with OpenCV")
                    result["quality_score"] = 0.0
                    return result

                blur_score = ImageQualityAnalyzer.calculate_blur_score(image_bgr)
                result["metrics"]["blur_score"] = round(blur_score, 2)
                if blur_score < min_blur:
                    result["issues"].append(f"Blurry image (blur score: {blur_score:.1f})")
                    quality_score -= 25

                sharpness = ImageQualityAnalyzer.calculate_sharpness(image_bgr)
                result["metrics"]["sharpness"] = round(sharpness, 3)
                if sharpness < min_sharp:
                    result["issues"].append(f"Low sharpness ({sharpness:.3f})")
                    quality_score -= 20

                noise_level = ImageQualityAnalyzer.estimate_noise(image_bgr)
                result["metrics"]["noise_level"] = round(noise_level, 2)
                if noise_level > max_noise:
                    result["issues"].append(f"High noise level ({noise_level:.1f})")
                    quality_score -= 15

                contrast = ImageQualityAnalyzer.calculate_contrast(image_bgr)
                mean_brightness, std_brightness = ImageQualityAnalyzer.calculate_brightness(image_bgr)

                artifact_score = ImageQualityAnalyzer.detect_compression_artifacts(image_bgr)
                result["metrics"]["compression_artifacts"] = round(artifact_score, 2)
                if artifact_score > 10.0:
                    result["issues"].append(f"Compression artifacts detected ({artifact_score:.1f})")
                    quality_score -= 10
            else:
                result["metrics"]["opencv_available"] = False
                result["metrics"]["note"] = (
                    "OpenCV not installed; using Pillow basic checks (install opencv-python and numpy for full metrics)"
                )
                contrast = pil_contrast
                mean_brightness = pil_brightness
                std_brightness = pil_contrast

            # Contrast & brightness checks (supported in both OpenCV and Pillow modes)
            result["metrics"]["contrast"] = round(contrast, 2)
            if contrast < min_contrast:
                result["issues"].append(f"Low contrast ({contrast:.1f})")
                quality_score -= 15

            result["metrics"]["brightness"] = round(mean_brightness, 1)
            result["metrics"]["brightness_std"] = round(std_brightness, 2)
            if mean_brightness < min_bright:
                result["issues"].append(f"Too dark (brightness: {mean_brightness:.1f})")
                quality_score -= 15
            elif mean_brightness > max_bright:
                result["issues"].append(f"Too bright/overexposed (brightness: {mean_brightness:.1f})")
                quality_score -= 15

            result["quality_score"] = max(0.0, min(100.0, quality_score))
            if result["quality_score"] < 50.0 or len(result["issues"]) >= 3:
                result["is_low_quality"] = True

        except Exception as e:
            result["is_low_quality"] = True
            result["issues"].append(f"Analysis error: {str(e)}")
            result["quality_score"] = 0.0
            logger.debug("Error analyzing image %s: %s", image_path, e)

        return result


class SitemapImageDownloader:
    """Main sitemap image downloader and local quality analyzer."""

    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

    def __init__(
        self,
        domain: Optional[str] = None,
        output_dir: str = "output/images",
        use_timestamp_subdir: bool = True,
        analysis_settings: Optional[Dict] = None,
        cancel_event: Optional[threading.Event] = None,
    ):
        """
        Initialize the sitemap image downloader.

        Args:
            domain: Target domain (e.g., 'https://example.com') or None for local analysis
            output_dir: Base directory for downloaded images
            use_timestamp_subdir: Whether to create a timestamped subdirectory for web downloads
            analysis_settings: Optional custom threshold overrides for ImageQualityAnalyzer
            cancel_event: Optional cooperative cancellation event
        """
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.analysis_settings = analysis_settings
        self.cancel_event = cancel_event
        self._stats_lock = threading.Lock()

        self.output_dir = Path(
            PathFormatter.normalize(
                output_dir,
                style="auto",
                expand_vars=True,
                expand_user=True,
            )
        )

        if domain:
            self.domain = URLFormatter.normalize(
                domain,
                scheme="auto",
                trailing_slash=False,
                lowercase=True,
            )
            self.parsed_domain = urlparse(self.domain)
            if use_timestamp_subdir:
                domain_name = self.parsed_domain.netloc.replace("www.", "").replace(".", "_")
                self.download_dir = self.output_dir / f"{domain_name}_{self.timestamp}"
            else:
                self.download_dir = self.output_dir
        else:
            self.domain = "local_analysis"
            self.parsed_domain = None
            self.download_dir = self.output_dir

        self._setup_directories()

        self.headers = {"User-Agent": self.USER_AGENT}
        self.sitemap_urls: List[str] = []
        self.selected_urls: List[str] = []
        self.downloaded_images: Dict[str, Dict] = {}
        self.stats = {
            "total_images": 0,
            "successful_downloads": 0,
            "failed_downloads": 0,
            "low_quality_images": 0,
        }

    def _is_cancelled(self) -> bool:
        return self.cancel_event is not None and self.cancel_event.is_set()

    def _setup_directories(self) -> None:
        self.download_dir.mkdir(parents=True, exist_ok=True)
        (self.download_dir / "high_quality").mkdir(exist_ok=True)
        (self.download_dir / "low_quality").mkdir(exist_ok=True)
        (self.download_dir / "metadata").mkdir(exist_ok=True)

    def fetch_sitemap(self) -> List[str]:
        """Fetch and parse sitemap XML (falling back to homepage if absent)."""
        _require_requests_and_bs4()
        logger.info("Fetching sitemap for %s...", self.domain)

        sitemap_urls_to_try = [
            URLFormatter.normalize(f"{self.domain}/sitemap.xml"),
            URLFormatter.normalize(f"{self.domain}/sitemap_index.xml"),
            URLFormatter.normalize(f"{self.domain}/sitemap-index.xml"),
            URLFormatter.normalize(f"{self.domain}/sitemap.php"),
        ]

        for sitemap_url in sitemap_urls_to_try:
            try:
                response = requests.get(sitemap_url, headers=self.headers, timeout=10)
                if response.status_code == 200:
                    urls = self._parse_sitemap(response.content)
                    if urls:
                        normalized_urls = [
                            URLFormatter.normalize(url, scheme="auto", trailing_slash=False, lowercase=True)
                            for url in urls
                        ]
                        self.sitemap_urls = sorted(set(normalized_urls))
                        logger.info("Found %d URLs in sitemap %s", len(self.sitemap_urls), sitemap_url)
                        return self.sitemap_urls
            except Exception as e:
                logger.debug("Failed to fetch %s: %s", sitemap_url, e)

        logger.warning("No sitemap found, using homepage only")
        self.sitemap_urls = [URLFormatter.normalize(self.domain, trailing_slash=False)]
        return self.sitemap_urls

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
                    except Exception as e:
                        logger.debug("Failed to fetch nested sitemap %s: %s", loc.text, e)

            for url_elem in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}url"):
                loc = url_elem.find("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
                if loc is not None and loc.text:
                    urls.append(loc.text)
        except Exception as e:
            logger.error("Error parsing sitemap: %s", e)

        return urls

    def show_page_selector(self, parent=None) -> List[str]:
        """Show interactive CustomTkinter dialog for selecting sitemap pages."""
        import customtkinter as ctk

        selected_urls: List[str] = []
        BaseClass = ctk.CTkToplevel if parent else ctk.CTk

        class PageSelectorApp(BaseClass):
            def __init__(self, urls, parent_window=None):
                if parent_window:
                    super().__init__(parent_window)
                    self.transient(parent_window)
                    self.grab_set()
                else:
                    super().__init__()

                self.urls = urls
                self.checkboxes = []
                self.checkbox_vars = []

                self.title(f"Select Pages to Crawl - {len(urls)} pages available")
                self.geometry("900x700")

                header_frame = ctk.CTkFrame(self)
                header_frame.pack(fill="x", padx=20, pady=10)
                ctk.CTkLabel(
                    header_frame,
                    text=f"Sitemap Image Downloader - {len(urls)} pages found",
                    font=("Roboto", 18, "bold"),
                ).pack(pady=10)

                control_frame = ctk.CTkFrame(self)
                control_frame.pack(fill="x", padx=20, pady=5)
                ctk.CTkButton(control_frame, text="Select All", command=self.select_all, width=110).pack(
                    side="left", padx=5
                )
                ctk.CTkButton(control_frame, text="Deselect All", command=self.deselect_all, width=110).pack(
                    side="left", padx=5
                )

                search_frame = ctk.CTkFrame(self)
                search_frame.pack(fill="x", padx=20, pady=5)
                ctk.CTkLabel(search_frame, text="Filter:", font=("Roboto", 14)).pack(side="left", padx=5)
                self.search_var = ctk.StringVar()
                self.search_var.trace_add("write", self.filter_urls)
                ctk.CTkEntry(
                    search_frame,
                    textvariable=self.search_var,
                    placeholder_text="Type to filter URLs...",
                    font=("Roboto", 14),
                ).pack(side="left", padx=5, fill="x", expand=True)

                self.scrollable_frame = ctk.CTkScrollableFrame(self, label_text="Select pages to crawl:")
                self.scrollable_frame.pack(fill="both", expand=True, padx=20, pady=10)

                for url in urls:
                    var = ctk.BooleanVar(value=True)
                    cb = ctk.CTkCheckBox(
                        self.scrollable_frame,
                        text=self._shorten_url(url),
                        variable=var,
                        command=self.update_status,
                        font=("Roboto", 14),
                    )
                    cb.pack(anchor="w", pady=2, padx=10)
                    cb.url = url
                    self.checkboxes.append(cb)
                    self.checkbox_vars.append(var)

                button_frame = ctk.CTkFrame(self)
                button_frame.pack(fill="x", padx=20, pady=10)
                ctk.CTkButton(
                    button_frame,
                    text="Confirm Selection",
                    command=self.confirm,
                    width=160,
                    border_width=1,
                    border_color="#99aebb",
                ).pack(side="left", padx=5)
                ctk.CTkButton(
                    button_frame,
                    text="Cancel",
                    command=self.cancel,
                    width=100,
                    fg_color=("#c95a5a", "#8c3b3b"),
                    hover_color=("#b04848", "#a14646"),
                ).pack(side="right", padx=5)

                self.status_label = ctk.CTkLabel(
                    button_frame,
                    text=f"{len(urls)} pages selected",
                    font=("Roboto", 14),
                )
                self.status_label.pack(side="left", padx=20)

            @staticmethod
            def _shorten_url(url: str, max_length: int = 100) -> str:
                return url if len(url) <= max_length else url[: max_length - 3] + "..."

            def select_all(self):
                for cb, var in zip(self.checkboxes, self.checkbox_vars):
                    if cb.winfo_viewable():
                        var.set(True)
                self.update_status()

            def deselect_all(self):
                for var in self.checkbox_vars:
                    var.set(False)
                self.update_status()

            def filter_urls(self, *_args):
                term = self.search_var.get().lower()
                for cb in self.checkboxes:
                    if term in cb.url.lower():
                        cb.pack(anchor="w", pady=2, padx=10)
                    else:
                        cb.pack_forget()
                self.update_status()

            def update_status(self):
                count = sum(var.get() for var in self.checkbox_vars)
                self.status_label.configure(text=f"{count} pages selected")

            def confirm(self):
                nonlocal selected_urls
                selected_urls = [cb.url for cb, var in zip(self.checkboxes, self.checkbox_vars) if var.get()]
                if parent:
                    self.destroy()
                else:
                    self.quit()
                    self.destroy()

            def cancel(self):
                nonlocal selected_urls
                selected_urls = []
                if parent:
                    self.destroy()
                else:
                    self.quit()
                    self.destroy()

        app = PageSelectorApp(self.sitemap_urls, parent_window=parent)
        if parent:
            parent.wait_window(app)
        else:
            app.mainloop()

        self.selected_urls = selected_urls
        return selected_urls

    def extract_images_from_page(self, url: str) -> List[str]:
        """Extract all image URLs from a webpage (<img>, <picture>, inline CSS backgrounds)."""
        _require_requests_and_bs4()
        image_urls: List[str] = []

        try:
            response = requests.get(url, headers=self.headers, timeout=15)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")

            for img in soup.find_all("img"):
                src = img.get("src") or img.get("data-src") or img.get("data-lazy-src")
                if src:
                    image_urls.append(urljoin(url, src))

            for picture in soup.find_all("picture"):
                for source in picture.find_all("source"):
                    srcset = source.get("srcset")
                    if srcset:
                        for url_part in srcset.split(","):
                            parts = url_part.strip().split()
                            if parts:
                                image_urls.append(urljoin(url, parts[0]))

            for elem in soup.find_all(style=True):
                style = elem.get("style", "")
                for match in re.findall(r'url\([\'"]?([^\'"()]+)[\'"]?\)', style):
                    absolute_url = urljoin(url, match)
                    if self._is_image_url(absolute_url):
                        image_urls.append(absolute_url)

            image_urls = sorted(set(image_urls))
        except Exception as e:
            logger.error("Failed to extract images from %s: %s", url, e)

        return image_urls

    @staticmethod
    def _is_image_url(url: str) -> bool:
        image_extensions = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".ico"}
        path_lower = urlparse(url).path.lower()
        return any(path_lower.endswith(ext) for ext in image_extensions)

    def download_image(self, image_url: str, source_page: str) -> Optional[Dict]:
        """Download and analyze a single image, sorting it into high_quality/ or low_quality/."""
        _require_requests_and_bs4()
        temp_path: Optional[Path] = None
        try:
            url_hash = hashlib.md5(image_url.encode()).hexdigest()[:8]
            parsed_url = urlparse(image_url)
            original_filename = os.path.basename(parsed_url.path)
            original_filename = re.sub(r'[<>:"/\\|?*]', "_", original_filename)

            if not original_filename or "." not in original_filename:
                original_filename = f"image_{url_hash}.jpg"

            response = requests.get(image_url, headers=self.headers, timeout=15, stream=True)
            response.raise_for_status()

            temp_path = self.download_dir / f"temp_{url_hash}_{original_filename}"
            with open(temp_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)

            file_size = temp_path.stat().st_size
            quality_result = ImageQualityAnalyzer.analyze_image(temp_path, file_size, self.analysis_settings)

            if quality_result["is_low_quality"]:
                final_dir = self.download_dir / "low_quality"
                with self._stats_lock:
                    self.stats["low_quality_images"] += 1
            else:
                final_dir = self.download_dir / "high_quality"

            final_path = final_dir / f"{url_hash}_{original_filename}"
            shutil.move(str(temp_path), str(final_path))
            temp_path = None

            return {
                "url": image_url,
                "source_page": source_page,
                "filename": final_path.name,
                "local_path": str(final_path),
                "file_size": file_size,
                "quality": quality_result,
                "downloaded_at": datetime.now().isoformat(),
            }
        except Exception as e:
            logger.error("Failed to download %s: %s", image_url, e)
            if temp_path is not None and temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass
            return None

    def download_images_from_pages(self, max_workers: int = 5) -> None:
        """Extract and download images from all selected pages in parallel."""
        _require_requests_and_bs4()
        all_image_urls = set()
        image_to_page_map: Dict[str, List[str]] = {}

        for page_url in self.selected_urls:
            if self._is_cancelled():
                break
            images = self.extract_images_from_page(page_url)
            for img_url in images:
                all_image_urls.add(img_url)
                image_to_page_map.setdefault(img_url, []).append(page_url)

        with self._stats_lock:
            self.stats["total_images"] = len(all_image_urls)

        if not all_image_urls or self._is_cancelled():
            return

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_url = {
                executor.submit(self.download_image, img_url, image_to_page_map[img_url][0]): img_url
                for img_url in all_image_urls
            }
            for future in as_completed(future_to_url):
                if self._is_cancelled():
                    break
                img_url = future_to_url[future]
                try:
                    result = future.result()
                    with self._stats_lock:
                        if result:
                            self.downloaded_images[img_url] = result
                            self.stats["successful_downloads"] += 1
                        else:
                            self.stats["failed_downloads"] += 1
                except Exception as e:
                    logger.error("Error downloading %s: %s", img_url, e)
                    with self._stats_lock:
                        self.stats["failed_downloads"] += 1

    def analyze_local_folder(
        self,
        max_workers: int = 5,
        confirm_callback: Optional[Callable[[int], bool]] = None,
    ) -> None:
        """Analyze all images in the working directory recursively and sort by quality."""
        self._setup_directories()
        image_extensions = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff", ".svg"}
        image_files: List[Path] = []

        for root, dirs, files in os.walk(self.download_dir):
            for excluded in ("metadata", "high_quality", "low_quality"):
                if excluded in dirs:
                    dirs.remove(excluded)
            for filename in files:
                path = Path(root) / filename
                if path.suffix.lower() in image_extensions:
                    image_files.append(path)

        with self._stats_lock:
            self.stats["total_images"] = len(image_files)

        if not image_files:
            logger.warning("No images found to analyze in %s", self.download_dir)
            return

        if len(image_files) > 300 and confirm_callback is not None:
            if not confirm_callback(len(image_files)):
                logger.info("Local analysis cancelled by user.")
                return

        def process_file(file_path: Path) -> Optional[Dict]:
            if self._is_cancelled():
                return None
            try:
                file_size = file_path.stat().st_size
                quality_result = ImageQualityAnalyzer.analyze_image(file_path, file_size, self.analysis_settings)

                if quality_result["is_low_quality"]:
                    final_dir = self.download_dir / "low_quality"
                    with self._stats_lock:
                        self.stats["low_quality_images"] += 1
                else:
                    final_dir = self.download_dir / "high_quality"

                final_path = final_dir / file_path.name
                if final_path.exists():
                    final_path = final_dir / f"{final_path.stem}_{int(datetime.now().timestamp())}{final_path.suffix}"

                shutil.move(str(file_path), str(final_path))
                return {
                    "url": f"file://{file_path.name}",
                    "source_page": "Local File",
                    "filename": final_path.name,
                    "local_path": str(final_path),
                    "file_size": file_size,
                    "quality": quality_result,
                    "downloaded_at": datetime.now().isoformat(),
                }
            except Exception as e:
                logger.error("Failed to analyze %s: %s", file_path, e)
                with self._stats_lock:
                    self.stats["failed_downloads"] += 1
                return None

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(process_file, f) for f in image_files]
            for future in as_completed(futures):
                if self._is_cancelled():
                    break
                result = future.result()
                if result:
                    with self._stats_lock:
                        self.downloaded_images[result["filename"]] = result
                        self.stats["successful_downloads"] += 1

    def save_metadata(self) -> Path:
        """Save download/analysis metadata JSON and human-readable summary report."""
        metadata_file = self.download_dir / "metadata" / "download_metadata.json"
        metadata = {
            "domain": self.domain,
            "timestamp": self.timestamp,
            "stats": self.stats,
            "selected_pages": self.selected_urls,
            "images": self.downloaded_images,
        }
        metadata_file.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        self._create_summary_report()
        return metadata_file

    def _create_summary_report(self) -> Path:
        """Create human-readable summary report."""
        report_file = self.download_dir / "metadata" / "summary_report.txt"
        lines = [
            "=" * 80,
            "SITEMAP IMAGE DOWNLOADER - SUMMARY REPORT",
            "=" * 80,
            "",
            f"Domain: {self.domain}",
            f"Download Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Download Directory: {self.download_dir}",
            "",
            "-" * 80,
            "STATISTICS",
            "-" * 80,
            f"Pages Crawled: {len(self.selected_urls)}",
            f"Total Images Found: {self.stats['total_images']}",
            f"Successfully Processed: {self.stats['successful_downloads']}",
            f"Failed: {self.stats['failed_downloads']}",
            f"Low Quality Images: {self.stats['low_quality_images']}",
            f"High Quality Images: {self.stats['successful_downloads'] - self.stats['low_quality_images']}",
            "",
        ]

        if self.stats["low_quality_images"] > 0:
            lines.extend(["-" * 80, "LOW QUALITY IMAGES DETAIL", "-" * 80, ""])
            for img_key, data in self.downloaded_images.items():
                if data["quality"]["is_low_quality"]:
                    lines.append(f"Filename: {data['filename']}")
                    lines.append(f"URL: {img_key}")
                    lines.append(f"Source Page: {data['source_page']}")
                    lines.append(f"Quality Score: {data['quality']['quality_score']:.1f}/100")
                    lines.append(f"Issues: {', '.join(data['quality']['issues'])}")
                    if data["quality"]["width"] and data["quality"]["height"]:
                        lines.append(f"Resolution: {data['quality']['width']}x{data['quality']['height']}")
                    lines.append(f"File Size: {data['file_size']:,} bytes")
                    lines.append("")

        report_file.write_text("\n".join(lines), encoding="utf-8")
        return report_file

    def run_download_workflow(self, interactive: bool = True) -> Dict:
        """Run the complete sitemap download workflow."""
        self.fetch_sitemap()
        if not self.sitemap_urls:
            return self.stats

        if interactive:
            selected = self.show_page_selector()
            if not selected:
                return self.stats
        else:
            self.selected_urls = list(self.sitemap_urls)

        self.download_images_from_pages()
        self.save_metadata()
        self._log_summary()
        return self.stats

    def run(self, interactive: bool = True) -> Dict:
        """Alias for run_download_workflow()."""
        return self.run_download_workflow(interactive=interactive)

    def run_analysis_workflow(self) -> Dict:
        """Run the local image analysis workflow."""
        self.analyze_local_folder()
        self.save_metadata()
        self._log_summary()
        return self.stats

    def _log_summary(self) -> None:
        logger.info("Total images: %d", self.stats["total_images"])
        logger.info("Successful: %d", self.stats["successful_downloads"])
        logger.info("Failed: %d", self.stats["failed_downloads"])
        logger.info("Low quality: %d", self.stats["low_quality_images"])
        logger.info(
            "High quality: %d",
            self.stats["successful_downloads"] - self.stats["low_quality_images"],
        )
        logger.info("Output directory: %s", self.download_dir)


@register_tool(
    name="sitemap_image_downloader",
    category="Automation",
    description="Fetch website sitemaps, select pages, download images, and analyze image quality.",
    label="Sitemap Image Downloader",
)
def run_sitemap_image_downloader(
    domain: str,
    output_dir: str = "output/images",
    interactive: bool = False,
    analysis_settings: Optional[Dict] = None,
) -> Dict:
    """Download and analyze images from a domain's sitemap."""
    downloader = SitemapImageDownloader(
        domain=domain,
        output_dir=output_dir,
        analysis_settings=analysis_settings,
    )
    return downloader.run_download_workflow(interactive=interactive)


def main() -> int:
    """CLI entry point for Sitemap Image Downloader."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Sitemap Image Downloader - Extract and analyze images from website sitemaps"
    )
    parser.add_argument("domain", nargs="?", help="Target domain (e.g., https://example.com)")
    parser.add_argument("--output-dir", default="output/images", help="Output directory")
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Download from all sitemap pages without opening the page selector GUI",
    )
    parser.add_argument(
        "--analyze-local",
        metavar="DIR",
        help="Run local image quality analysis on an existing directory instead of crawling a domain",
    )

    args = parser.parse_args()
    setup_logging()

    if args.analyze_local:
        downloader = SitemapImageDownloader(domain=None, output_dir=args.analyze_local)
        downloader.run_analysis_workflow()
        return 0

    if not args.domain:
        parser.print_help()
        return 1

    downloader = SitemapImageDownloader(domain=args.domain, output_dir=args.output_dir)
    downloader.run_download_workflow(interactive=not args.non_interactive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Unit tests for SiteCrawler soft-404 detection, sitemap parsing, archiving, and optional Selenium handling."""

from __future__ import annotations

import json
import tarfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from automation import site_crawler as sc_module
from automation.site_crawler import SiteCrawler


ACTUAL_404_HTML = """
<!DOCTYPE html>
<html>
<head><title>404 - Page Not Found</title></head>
<body>
    <h1>Oops! Page Not Found</h1>
    <p>The page you're looking for doesn't exist.</p>
</body>
</html>
"""

VALID_ABOUT_HTML = """
<!DOCTYPE html>
<html>
<head><title>About Us - My Company</title></head>
<body>
    <h1>About Us</h1>
    <p>We are a company that builds reliable automation tooling. Here is a lot of content
    about what we do, our mission, our vision, our engineering team members, and much more
    information that makes this a real page with substantial content.</p>
    <p>More paragraphs and detailed company history follow here to ensure clear differentiation.</p>
</body>
</html>
"""

SHORT_ERROR_HTML = """
<!DOCTYPE html>
<html>
<head><title>Error</title></head>
<body><p>Error</p></body>
</html>
"""

SPANISH_404_HTML = """
<!DOCTYPE html>
<html>
<head><title>Página no encontrada</title></head>
<body>
    <h1>Página no encontrada</h1>
    <p>Lo sentimos, la página que buscas no existe.</p>
</body>
</html>
"""


class TestSoft404Heuristics:
    """Tests for standalone HTML soft-404 heuristics."""

    @pytest.mark.parametrize(
        ("name", "html", "expected"),
        [
            ("Actual 404 Page", ACTUAL_404_HTML, True),
            ("Valid Page", VALID_ABOUT_HTML, False),
            ("Short Error Page", SHORT_ERROR_HTML, True),
            ("Multilingual 404 (Spanish)", SPANISH_404_HTML, True),
        ],
    )
    def test_soft_404_heuristics(self, name, html, expected):
        is_404, _reason = SiteCrawler.detect_soft_404_heuristics(html)
        assert is_404 is expected, f"Failed soft-404 heuristic for {name}"


class TestSiteCrawlerSoft404AndCore:
    """Tests for SiteCrawler hybrid soft-404 logic and archival utilities."""

    def _make_crawler(self, tmp_path: Path) -> SiteCrawler:
        return SiteCrawler(
            domain="https://example.com/",
            output_dir=str(tmp_path / "crawl_out"),
            register_signals=False,
        )

    def test_common_pages_loaded_from_bundled_json(self, tmp_path: Path):
        crawler = self._make_crawler(tmp_path)
        assert len(crawler.common_pages) > 50
        assert "about" in crawler.common_pages
        assert "contact" in crawler.common_pages

    def test_hybrid_soft_404_detects_matching_control_page(self, tmp_path: Path, monkeypatch):
        crawler = self._make_crawler(tmp_path)

        control_resp = MagicMock(status_code=200, text=ACTUAL_404_HTML)
        monkeypatch.setattr("automation.site_crawler.requests.get", lambda *a, **kw: control_resp)

        is_404, reason = crawler._is_soft_404("https://example.com/missing", ACTUAL_404_HTML, 200)
        assert is_404 is True
        assert "similarity" in reason or "pattern" in reason

        is_valid_404, valid_reason = crawler._is_soft_404("https://example.com/about", VALID_ABOUT_HTML, 200)
        assert is_valid_404 is False
        assert valid_reason == "valid_page"

    def test_hybrid_soft_404_proper_404_site(self, tmp_path: Path, monkeypatch):
        crawler = self._make_crawler(tmp_path)

        control_resp = MagicMock(status_code=404, text="Not Found")
        monkeypatch.setattr("automation.site_crawler.requests.get", lambda *a, **kw: control_resp)

        is_404, reason = crawler._is_soft_404("https://example.com/about", VALID_ABOUT_HTML, 200)
        assert is_404 is False
        assert reason == "site_behaves_correctly"

        is_true_404, true_reason = crawler._is_soft_404("https://example.com/missing", ACTUAL_404_HTML, 404)
        assert is_true_404 is True
        assert true_reason == "true_404_status"

    def test_remove_dynamic_content_normalizes_dates_and_uuids(self, tmp_path: Path):
        crawler = self._make_crawler(tmp_path)
        raw = "Page missing on 2026-12-07 10:20:30 id=550e8400-e29b-41d4-a716-446655440000 session_id=abc123"
        cleaned = crawler._remove_dynamic_content(raw)
        assert "DATE" in cleaned
        assert "TIME" in cleaned
        assert "UUID" in cleaned
        assert "SESSIONID" in cleaned

    def test_parse_sitemap_and_sanitize_filename(self, tmp_path: Path):
        crawler = self._make_crawler(tmp_path)
        xml_bytes = b"""<?xml version="1.0" encoding="UTF-8"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <url><loc>https://example.com/</loc></url>
            <url><loc>https://example.com/blog/post-1?ref=home</loc></url>
        </urlset>"""
        urls = crawler._parse_sitemap(xml_bytes)
        assert urls == ["https://example.com/", "https://example.com/blog/post-1?ref=home"]
        assert crawler._sanitize_filename("https://example.com/") == "index"
        assert crawler._sanitize_filename("https://example.com/blog/post-1?ref=home") == "blog_post-1_ref-home"

    def test_archive_versioning_compresses_previous_crawl(self, tmp_path: Path):
        out_dir = tmp_path / "crawl_out"
        crawler1 = SiteCrawler(domain="https://example.com", output_dir=str(out_dir), register_signals=False)
        crawler1.timestamp = "20260101_000001"
        crawler1._save_page_source("https://example.com/about", VALID_ABOUT_HTML)
        crawler1._save_metadata()
        assert (crawler1.current_crawl_dir / "pages" / "about.html").is_file()

        # Starting a second crawler should archive the previous `current/` into `archives/crawl_20260101_000001.tar.xz`
        crawler2 = SiteCrawler(domain="https://example.com", output_dir=str(out_dir), register_signals=False)
        expected_archive = crawler2.archive_dir / "crawl_20260101_000001.tar.xz"
        assert expected_archive.is_file()
        with tarfile.open(expected_archive, "r:xz") as tar:
            names = tar.getnames()
            assert any("about.html" in n for n in names)
        assert not (crawler2.current_crawl_dir / "pages" / "about.html").exists()

    def test_missing_selenium_fails_gracefully(self, tmp_path: Path, monkeypatch):
        crawler = self._make_crawler(tmp_path)
        monkeypatch.setattr(sc_module, "HAS_SELENIUM", False)
        with pytest.raises(ImportError, match="Selenium is required"):
            crawler.crawl()

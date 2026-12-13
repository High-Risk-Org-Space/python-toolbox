"""Unit tests for SitemapImageDownloader and ImageQualityAnalyzer."""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image, ImageDraw

from automation import sitemap_image_downloader as sid_module
from automation.sitemap_image_downloader import ImageQualityAnalyzer, SitemapImageDownloader


def _create_pattern_image(path: Path, size=(800, 600), quality=92) -> Path:
    """Create a high-contrast checkerboard/stripe test image using Pillow only."""
    img = Image.new("RGB", size, color=(20, 20, 20))
    draw = ImageDraw.Draw(img)
    step = 24
    for y in range(0, size[1], step):
        for x in range(0, size[0], step):
            if (x // step + y // step) % 2 == 0:
                draw.rectangle([x, y, x + step - 1, y + step - 1], fill=(235, 235, 235))
    img.save(path, format="JPEG", quality=quality)
    return path


def _create_flat_image(path: Path, size=(800, 600), color=(128, 128, 128)) -> Path:
    img = Image.new("RGB", size, color=color)
    img.save(path, format="JPEG", quality=85)
    return path


class TestImageQualityAnalyzer:
    """Tests for basic Pillow checks, graceful OpenCV fallback, and OpenCV scoring branch."""

    def test_high_quality_image_passes(self, tmp_path: Path):
        img_path = _create_pattern_image(tmp_path / "high_quality.jpg", size=(1200, 800))
        result = ImageQualityAnalyzer.analyze_image(img_path, img_path.stat().st_size)
        assert result["width"] == 1200
        assert result["height"] == 800
        assert result["format"] == "JPEG"
        assert result["is_low_quality"] is False
        assert result["quality_score"] >= 80.0

    def test_low_resolution_and_small_file_flagged(self, tmp_path: Path):
        img_path = _create_pattern_image(tmp_path / "low_res.jpg", size=(100, 100))
        result = ImageQualityAnalyzer.analyze_image(img_path, img_path.stat().st_size)
        assert any("Low resolution" in issue for issue in result["issues"])
        assert result["quality_score"] <= 70.0

    def test_extreme_aspect_ratio_flagged(self, tmp_path: Path):
        img_path = _create_pattern_image(tmp_path / "extreme_wide.jpg", size=(1000, 100))
        result = ImageQualityAnalyzer.analyze_image(img_path, img_path.stat().st_size)
        assert result["aspect_ratio"] == pytest.approx(10.0)
        assert any("Extreme aspect ratio" in issue for issue in result["issues"])
        assert result["is_low_quality"] is True

    def test_flat_low_contrast_image_penalized(self, tmp_path: Path):
        img_path = _create_flat_image(tmp_path / "flat.jpg", size=(600, 600), color=(5, 5, 5))
        result = ImageQualityAnalyzer.analyze_image(img_path, img_path.stat().st_size)
        assert any("Low contrast" in issue for issue in result["issues"])
        assert any("Too dark" in issue for issue in result["issues"])

    def test_svg_treated_as_high_quality(self, tmp_path: Path):
        svg_path = tmp_path / "logo.svg"
        svg_path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"></svg>', encoding="utf-8")
        result = ImageQualityAnalyzer.analyze_image(svg_path, svg_path.stat().st_size)
        assert result["format"] == "SVG"
        assert result["is_low_quality"] is False
        assert result["quality_score"] == 100.0

    def test_graceful_fallback_when_opencv_missing(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr(sid_module, "HAS_OPENCV", False)
        img_path = _create_pattern_image(tmp_path / "ok.jpg", size=(800, 600))
        result = ImageQualityAnalyzer.analyze_image(img_path, img_path.stat().st_size)
        assert result["metrics"]["opencv_available"] is False
        assert result["is_low_quality"] is False

        with pytest.raises(ImportError, match="OpenCV"):
            ImageQualityAnalyzer.calculate_blur_score(None)

    def test_opencv_blur_branch_via_mock(self, tmp_path: Path, monkeypatch):
        """Verify OpenCV scoring branch flags blurry/noisy/artifact images even without cv2 installed."""
        img_path = _create_pattern_image(tmp_path / "blurry.jpg", size=(800, 600))

        fake_cv2 = MagicMock()
        fake_cv2.imread.return_value = object()
        monkeypatch.setattr(sid_module, "HAS_OPENCV", True)
        monkeypatch.setattr(sid_module, "cv2", fake_cv2)
        monkeypatch.setattr(ImageQualityAnalyzer, "calculate_blur_score", staticmethod(lambda _: 12.5))
        monkeypatch.setattr(ImageQualityAnalyzer, "calculate_sharpness", staticmethod(lambda _: 0.02))
        monkeypatch.setattr(ImageQualityAnalyzer, "estimate_noise", staticmethod(lambda _: 40.0))
        monkeypatch.setattr(ImageQualityAnalyzer, "calculate_contrast", staticmethod(lambda _: 50.0))
        monkeypatch.setattr(ImageQualityAnalyzer, "calculate_brightness", staticmethod(lambda _: (120.0, 50.0)))
        monkeypatch.setattr(ImageQualityAnalyzer, "detect_compression_artifacts", staticmethod(lambda _: 15.0))

        result = ImageQualityAnalyzer.analyze_image(img_path, img_path.stat().st_size)
        assert result["is_low_quality"] is True
        assert result["metrics"]["blur_score"] == 12.5
        assert any("Blurry image" in issue for issue in result["issues"])
        assert any("Low sharpness" in issue for issue in result["issues"])
        assert any("High noise level" in issue for issue in result["issues"])
        assert any("Compression artifacts" in issue for issue in result["issues"])


class TestSitemapImageDownloader:
    """Tests for sitemap fetching, image extraction, downloading, and local analysis."""

    def test_fetch_sitemap_parses_urls(self, tmp_path: Path, monkeypatch):
        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <url><loc>https://example.com/page-b/</loc></url>
            <url><loc>https://example.com/page-a</loc></url>
        </urlset>"""
        mock_resp = MagicMock(status_code=200, content=xml)
        monkeypatch.setattr("automation.sitemap_image_downloader.requests.get", lambda *a, **kw: mock_resp)

        dl = SitemapImageDownloader("https://example.com", output_dir=str(tmp_path), use_timestamp_subdir=False)
        urls = dl.fetch_sitemap()
        assert urls == ["https://example.com/page-a", "https://example.com/page-b"]

    def test_extract_images_from_page_handles_img_picture_and_css(self, tmp_path: Path, monkeypatch):
        html = """
        <html><body>
            <img src="/static/hero.jpg">
            <img data-src="https://cdn.example.com/lazy.png">
            <picture><source srcset="/img/pic-1x.webp 1x, /img/pic-2x.webp 2x"></picture>
            <div style="background-image: url('/bg/banner.jpg')"></div>
        </body></html>
        """
        mock_resp = MagicMock(status_code=200, text=html)
        mock_resp.raise_for_status = MagicMock()
        monkeypatch.setattr("automation.sitemap_image_downloader.requests.get", lambda *a, **kw: mock_resp)

        dl = SitemapImageDownloader("https://example.com", output_dir=str(tmp_path), use_timestamp_subdir=False)
        urls = dl.extract_images_from_page("https://example.com/gallery")
        assert "https://example.com/static/hero.jpg" in urls
        assert "https://cdn.example.com/lazy.png" in urls
        assert "https://example.com/img/pic-1x.webp" in urls
        assert "https://example.com/img/pic-2x.webp" in urls
        assert "https://example.com/bg/banner.jpg" in urls

    def test_download_image_sorts_and_saves_metadata(self, tmp_path: Path, monkeypatch):
        img_buf = BytesIO()
        tmp_img = _create_pattern_image(tmp_path / "source.jpg", size=(800, 600))
        img_bytes = tmp_img.read_bytes()
        tmp_img.unlink()

        mock_resp = MagicMock(status_code=200)
        mock_resp.raise_for_status = MagicMock()
        mock_resp.iter_content = lambda chunk_size=8192: [img_bytes]
        monkeypatch.setattr("automation.sitemap_image_downloader.requests.get", lambda *a, **kw: mock_resp)

        dl = SitemapImageDownloader("https://example.com", output_dir=str(tmp_path / "out"), use_timestamp_subdir=False)
        dl.selected_urls = ["https://example.com/gallery"]
        res = dl.download_image("https://example.com/static/hero.jpg", "https://example.com/gallery")
        assert res is not None
        assert Path(res["local_path"]).parent.name == "high_quality"
        assert Path(res["local_path"]).is_file()

        dl.downloaded_images[res["url"]] = res
        dl.stats["total_images"] = 1
        dl.stats["successful_downloads"] = 1
        meta_path = dl.save_metadata()
        assert meta_path.is_file()
        assert (dl.download_dir / "metadata" / "summary_report.txt").is_file()
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert meta["stats"]["successful_downloads"] == 1

    def test_analyze_local_folder_classifies_images(self, tmp_path: Path):
        work_dir = tmp_path / "local_imgs"
        work_dir.mkdir()
        _create_pattern_image(work_dir / "good.jpg", size=(900, 700))
        _create_pattern_image(work_dir / "bad.jpg", size=(1000, 100))

        dl = SitemapImageDownloader(domain=None, output_dir=str(work_dir))
        dl.run_analysis_workflow()

        assert dl.stats["total_images"] == 2
        assert dl.stats["successful_downloads"] == 2
        assert dl.stats["low_quality_images"] == 1
        assert (work_dir / "high_quality" / "good.jpg").is_file()
        assert (work_dir / "low_quality" / "bad.jpg").is_file()
        assert (work_dir / "metadata" / "download_metadata.json").is_file()
        assert (work_dir / "metadata" / "summary_report.txt").is_file()

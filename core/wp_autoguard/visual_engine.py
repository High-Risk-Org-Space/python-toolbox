from PIL import Image, ImageChops
import logging
import os

try:  # only needed for type hints; comparison works without Playwright
    from playwright.async_api import Page
except Exception:  # pragma: no cover
    Page = object


class VisualEngine:
    def __init__(self):
        self.logger = logging.getLogger("WPAutoGuard.Visual")

    async def capture_snapshot(self, page: Page, url: str, output_path: str):
        """Captures a full-page screenshot."""
        try:
            self.logger.info(f"Capturing snapshot for {url}")
            # domcontentloaded, not load: a restored/slow site may hang
            # on external assets long after it is visibly responding.
            await page.goto(url, wait_until="domcontentloaded",
                            timeout=60000)
            await page.screenshot(path=output_path, full_page=True)
            return True
        except Exception as e:
            self.logger.error(f"Snapshot failed: {e}")
            return False

    def diff_fraction(self, path_a: str, path_b: str):
        """Fraction of pixels that differ, in [0.0, 1.0], or None on error.

        The denominator is the union canvas (max width x max height).
        Pixels present in only one image (size mismatch) count as
        differing, so a size change alone can exceed the threshold.
        """
        if not os.path.exists(path_a) or not os.path.exists(path_b):
            self.logger.error("One or both comparison images do not exist.")
            return None
        try:
            with Image.open(path_a) as a, Image.open(path_b) as b:
                img_a = a.convert('RGB')
                img_b = b.convert('RGB')
        except Exception as e:
            self.logger.error(f"Comparison failed: {e}")
            return None

        union_w = max(img_a.width, img_b.width)
        union_h = max(img_a.height, img_b.height)
        union_area = union_w * union_h
        if union_area == 0:
            return None
        overlap_w = min(img_a.width, img_b.width)
        overlap_h = min(img_a.height, img_b.height)
        overlap_area = overlap_w * overlap_h

        differing = union_area - overlap_area  # non-overlapping pixels
        if overlap_area:
            diff = ImageChops.difference(
                img_a.crop((0, 0, overlap_w, overlap_h)),
                img_b.crop((0, 0, overlap_w, overlap_h)),
            )
            r, g, b = diff.split()
            strongest = ImageChops.lighter(ImageChops.lighter(r, g), b)
            identical = strongest.histogram()[0]
            differing += overlap_area - identical
        return differing / union_area

    def compare_images(self, path_a: str, path_b: str,
                       threshold: float = 0.0) -> bool:
        """True when the differing-pixel fraction is at most `threshold`.

        `threshold` is a fraction (0.05 = 5% of pixels may differ).
        A fraction exactly equal to the threshold passes.
        """
        try:
            threshold = float(threshold)
        except (TypeError, ValueError):
            self.logger.error(f"Invalid visual threshold: {threshold!r}")
            return False
        threshold = min(max(threshold, 0.0), 1.0)
        fraction = self.diff_fraction(path_a, path_b)
        if fraction is None:
            return False
        passed = fraction <= threshold
        self.logger.info(
            f"Visual diff {fraction:.4%} vs threshold {threshold:.4%} "
            f"between {path_a} and {path_b}: "
            f"{'within threshold' if passed else 'REGRESSION'}")
        return passed

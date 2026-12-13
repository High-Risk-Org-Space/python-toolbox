import unittest
import os
import tempfile
import shutil
from PIL import Image
from core.wp_autoguard.visual_engine import VisualEngine


class TestVisualEngine(unittest.TestCase):
    def setUp(self):
        self.visual = VisualEngine()
        self.test_dir = tempfile.mkdtemp()
        self.path_a = os.path.join(self.test_dir, "test_img_a.png")
        self.path_b = os.path.join(self.test_dir, "test_img_b.png")

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def _save_pair(self, differing_pixels, size=(100, 100)):
        """White image vs same image with N black pixels (row-major)."""
        img_a = Image.new('RGB', size, color='white')
        img_b = Image.new('RGB', size, color='white')
        px = img_b.load()
        for i in range(differing_pixels):
            px[i % size[0], i // size[0]] = (0, 0, 0)
        img_a.save(self.path_a)
        img_b.save(self.path_b)

    def test_compare_images_different_sizes_same_overlap(self):
        img_a = Image.new('RGB', (100, 100), color='red')
        img_b = Image.new('RGB', (100, 110), color='red')
        img_a.save(self.path_a)
        img_b.save(self.path_b)
        # At threshold 0 the size mismatch alone must fail.
        result = self.visual.compare_images(self.path_a, self.path_b)
        self.assertFalse(
            result,
            "Images of different sizes should not be considered identical.")

    def test_size_mismatch_counts_toward_threshold(self):
        # 100x100 vs 100x110: 1000 of 11000 union pixels differ (~9.09%).
        Image.new('RGB', (100, 100), color='red').save(self.path_a)
        Image.new('RGB', (100, 110), color='red').save(self.path_b)
        self.assertAlmostEqual(
            self.visual.diff_fraction(self.path_a, self.path_b),
            1000 / 11000)
        self.assertFalse(
            self.visual.compare_images(self.path_a, self.path_b, 0.05))
        self.assertTrue(
            self.visual.compare_images(self.path_a, self.path_b, 0.10))

    def test_identical_images_pass_at_zero_threshold(self):
        self._save_pair(0)
        self.assertTrue(self.visual.compare_images(self.path_a, self.path_b))

    def test_diff_below_threshold_passes(self):
        self._save_pair(400)  # 4% of 10000
        self.assertTrue(
            self.visual.compare_images(self.path_a, self.path_b, 0.05))

    def test_diff_above_threshold_fails(self):
        self._save_pair(600)  # 6% of 10000
        self.assertFalse(
            self.visual.compare_images(self.path_a, self.path_b, 0.05))

    def test_diff_exactly_at_threshold_passes(self):
        self._save_pair(500)  # exactly 5%
        self.assertAlmostEqual(
            self.visual.diff_fraction(self.path_a, self.path_b), 0.05)
        self.assertTrue(
            self.visual.compare_images(self.path_a, self.path_b, 0.05))

    def test_missing_image_fails(self):
        self._save_pair(0)
        self.assertFalse(self.visual.compare_images(
            self.path_a, os.path.join(self.test_dir, "nope.png"), 1.0))


if __name__ == "__main__":
    unittest.main()

import unittest
import os
import shutil
from core.patterns import (
    run_batch_operation,
    SubfolderFileTransferStrategy,
    CounterBasedRenameStrategy,
    SplitAndRenameStrategy,
)

class TestFileTransferStrategies(unittest.TestCase):
    def setUp(self):
        """Set up a temporary directory structure for testing."""
        self.test_dir = "temp_test_dir"
        self.src_dir = os.path.join(self.test_dir, "src")
        self.dst_dir = os.path.join(self.test_dir, "dst")

        # Create directories
        os.makedirs(os.path.join(self.src_dir, "sub1"), exist_ok=True)
        os.makedirs(os.path.join(self.src_dir, "sub2"), exist_ok=True)
        os.makedirs(self.dst_dir, exist_ok=True)

        # Create dummy files
        with open(os.path.join(self.src_dir, "sub1", "test.txt"), "w") as f:
            f.write("sub1")
        with open(os.path.join(self.src_dir, "sub2", "test.txt"), "w") as f:
            f.write("sub2")
        with open(os.path.join(self.src_dir, "a_b.txt"), "w") as f:
            f.write("a_b")
        with open(os.path.join(self.src_dir, "c.txt"), "w") as f:
            f.write("c")

    def tearDown(self):
        """Clean up the temporary directory."""
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def test_subfolder_file_transfer_strategy(self):
        """Test copying a specific file from sub-folders."""
        strategy = SubfolderFileTransferStrategy(dst_dir=self.dst_dir, filename="test.txt")
        run_batch_operation(self.src_dir, strategy)

        self.assertTrue(os.path.exists(os.path.join(self.dst_dir, "1.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.dst_dir, "2.txt")))
        with open(os.path.join(self.dst_dir, "1.txt"), "r") as f:
            self.assertEqual(f.read(), "sub1")
        with open(os.path.join(self.dst_dir, "2.txt"), "r") as f:
            self.assertEqual(f.read(), "sub2")

    def test_counter_based_rename_strategy(self):
        """Test renaming files with a prefix and counter."""
        strategy = CounterBasedRenameStrategy(prefix="file_", directory=self.src_dir)
        run_batch_operation(self.src_dir, strategy)

        self.assertTrue(os.path.exists(os.path.join(self.src_dir, "file_1.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.src_dir, "file_2.txt")))

    def test_counter_based_rename_strategy_with_suffix(self):
        """Test renaming files with a prefix, counter, and custom suffix."""
        strategy = CounterBasedRenameStrategy(prefix="img_", suffix=".jpg", directory=self.src_dir)
        run_batch_operation(self.src_dir, strategy)

        self.assertTrue(os.path.exists(os.path.join(self.src_dir, "img_1.jpg")))
        self.assertTrue(os.path.exists(os.path.join(self.src_dir, "img_2.jpg")))

    def test_split_and_rename_strategy(self):
        """Test renaming files by splitting at the first underscore."""
        strategy = SplitAndRenameStrategy(directory=self.src_dir)
        run_batch_operation(self.src_dir, strategy)

        self.assertTrue(os.path.exists(os.path.join(self.src_dir, "a.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.src_dir, "a_b.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.src_dir, "c.txt"))) # Should not be renamed

if __name__ == "__main__":
    unittest.main()

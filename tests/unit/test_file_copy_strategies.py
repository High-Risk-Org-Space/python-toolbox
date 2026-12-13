import unittest
import os
import shutil
from core.filesystem import FileCopyManager

class TestFileCopyStrategies(unittest.TestCase):

    def setUp(self):
        """Set up temporary source and destination directories for testing."""
        self.source_dir = 'test_source_dir'
        self.dest_dir = 'test_dest_dir'
        os.makedirs(os.path.join(self.source_dir, 'subdir'), exist_ok=True)
        with open(os.path.join(self.source_dir, 'file1.txt'), 'w') as f:
            f.write('file1 content')
        with open(os.path.join(self.source_dir, 'subdir', 'file2.txt'), 'w') as f:
            f.write('file2 content')
        with open(os.path.join(self.source_dir, 'image.jpg'), 'w') as f:
            f.write('image content')

    def tearDown(self):
        """Clean up the temporary directories."""
        if os.path.exists(self.source_dir):
            shutil.rmtree(self.source_dir)
        if os.path.exists(self.dest_dir):
            shutil.rmtree(self.dest_dir)

    def test_flatten_copy_strategy(self):
        """Test the 'flatten' strategy copies all files to a single directory."""
        FileCopyManager.copy(self.source_dir, self.dest_dir, strategy='flatten')

        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'file1.txt')))
        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'file2.txt')))
        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'image.jpg')))
        self.assertFalse(os.path.exists(os.path.join(self.dest_dir, 'subdir')))

    def test_preserve_structure_copy_strategy(self):
        """Test the 'preserve' strategy copies files and preserves the directory structure."""
        FileCopyManager.copy(self.source_dir, self.dest_dir, strategy='preserve')

        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'file1.txt')))
        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'subdir', 'file2.txt')))
        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'image.jpg')))

    def test_structure_only_copy_strategy(self):
        """Test the copy_structure method copies only the directory structure."""
        FileCopyManager.copy_structure(self.source_dir, self.dest_dir)

        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'subdir')))
        self.assertFalse(os.path.exists(os.path.join(self.dest_dir, 'file1.txt')))
        self.assertFalse(os.path.exists(os.path.join(self.dest_dir, 'subdir', 'file2.txt')))

    def test_filtered_copy_strategy_by_extension(self):
        """Test the 'filtered' strategy copies files based on an extension filter."""
        FileCopyManager.copy(self.source_dir, self.dest_dir, strategy='filtered', extensions=['.jpg'])

        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'image.jpg')))
        self.assertFalse(os.path.exists(os.path.join(self.dest_dir, 'file1.txt')))
        self.assertFalse(os.path.exists(os.path.join(self.dest_dir, 'subdir', 'file2.txt')))

    def test_filtered_copy_strategy_by_size(self):
        """Test the 'filtered' strategy copies files based on a size filter."""
        # file1.txt is 13 bytes, file2.txt is 13 bytes, image.jpg is 13 bytes
        FileCopyManager.copy(self.source_dir, self.dest_dir, strategy='filtered', min_size=10, max_size=15)

        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'file1.txt')))
        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'subdir', 'file2.txt')))
        self.assertTrue(os.path.exists(os.path.join(self.dest_dir, 'image.jpg')))

        # Now test with a size that should exclude all files
        shutil.rmtree(self.dest_dir)
        os.makedirs(self.dest_dir)  # Recreate dest_dir for the next test
        FileCopyManager.copy(self.source_dir, self.dest_dir, strategy='filtered', min_size=20)

        self.assertFalse(os.path.exists(os.path.join(self.dest_dir, 'file1.txt')))

if __name__ == "__main__":
    unittest.main()

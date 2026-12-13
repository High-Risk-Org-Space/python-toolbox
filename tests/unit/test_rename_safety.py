import unittest
import os
import tempfile
import shutil
from core.filesystem import FileSystemManager

class TestRenameSafety(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.file1 = os.path.join(self.test_dir, "file1.txt")
        self.file2 = os.path.join(self.test_dir, "file2.txt")
        with open(self.file1, "w") as f:
            f.write("content1")
        with open(self.file2, "w") as f:
            f.write("content2")

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_rename_file_no_overwrite(self):
        """Verify that rename_file does not overwrite an existing file."""
        # By default, it should now use number_suffix or similar
        FileSystemManager.rename_file(self.file1, self.file2)

        # Original file1 should be gone
        self.assertFalse(os.path.exists(self.file1))

        # file2 should still exist and have its original content
        with open(self.file2, "r") as f:
            self.assertEqual(f.read(), "content2")

        # There should be a new file with a suffix
        expected_new_path = os.path.join(self.test_dir, "file2_1.txt")
        self.assertTrue(os.path.exists(expected_new_path))
        with open(expected_new_path, "r") as f:
            self.assertEqual(f.read(), "content1")

    def test_rename_file_fail_strategy(self):
        """Verify that rename_file with 'fail' strategy raises FileExistsError."""
        with self.assertRaises(FileExistsError):
            FileSystemManager.rename_file(self.file1, self.file2, on_conflict='fail')

if __name__ == "__main__":
    unittest.main()

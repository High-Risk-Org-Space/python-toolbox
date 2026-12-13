import unittest
import os
import shutil
import logging
from unittest.mock import patch
from core.filesystem import FileSystemManager

class TestFileSystemManager(unittest.TestCase):

    def setUp(self):
        """Set up a temporary directory for testing."""
        self.test_dir = 'test_temp_dir_manager'
        os.makedirs(self.test_dir, exist_ok=True)

    def tearDown(self):
        """Clean up the temporary directory."""
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    @patch('logging.warning')
    def test_remove_empty_dirs_handles_os_error_gracefully(self, mock_logging_warning):
        """
        🛡️ Aegis: Test that remove_empty_dirs logs a warning and continues
        if a directory cannot be removed due to a race condition.
        """
        # Arrange: Create a directory structure that appears to be removable
        empty_dir = os.path.join(self.test_dir, "subdir", "empty")
        os.makedirs(empty_dir)

        # Get the absolute path for comparison, as the function under test will normalize it.
        abs_empty_dir = os.path.abspath(empty_dir)
        original_rmdir = os.rmdir

        def rmdir_race_condition_simulator(path):
            """
            This simulator mocks the race condition. It compares absolute paths
            and raises an OSError for the target directory to simulate a file
            being created just before deletion.
            """
            if os.path.abspath(path) == abs_empty_dir:
                raise OSError(f"Directory not empty: {path}")
            else:
                original_rmdir(path)

        with patch('os.rmdir', side_effect=rmdir_race_condition_simulator):
            # Act: Run the function. We expect it to try to delete `empty`, fail,
            # log a warning, and then continue without crashing.
            FileSystemManager.remove_empty_dirs(self.test_dir)

        # Assert: Check that a warning was logged.
        mock_logging_warning.assert_called()

if __name__ == "__main__":
    unittest.main()

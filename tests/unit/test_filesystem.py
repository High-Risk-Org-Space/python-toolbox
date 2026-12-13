import unittest
import os
import tempfile
import shutil
from unittest.mock import patch
from core.filesystem import FileSystemManager, FileNamingManager

class TestFileSystemManager(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.source_file = os.path.join(self.test_dir, "source.txt")
        with open(self.source_file, "w") as f:
            f.write("test")

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_move_file_to_directory(self):
        """Test moving a file to a destination directory."""
        dest_dir = os.path.join(self.test_dir, "dest_dir")
        os.makedirs(dest_dir)

        FileSystemManager.move_file(self.source_file, dest_dir)

        expected_dest_file = os.path.join(dest_dir, "source.txt")
        self.assertTrue(os.path.exists(expected_dest_file))
        self.assertFalse(os.path.exists(self.source_file))

    def test_rename_file_non_existent_source(self):
        """Test that renaming a non-existent file raises FileNotFoundError."""
        non_existent_source = os.path.join(self.test_dir, "non_existent.txt")
        dest_file = os.path.join(self.test_dir, "dest.txt")

        # 🛡️ Aegis: Re-raised exceptions are now the expected behavior for
        # core I/O operations. This allows calling contexts (like batch
        # processors) to handle failures predictably.
        with self.assertRaises(FileNotFoundError):
            FileSystemManager.rename_file(non_existent_source, dest_file)

    def test_batch_operation(self):
        """Test batch_operation applies an operation to multiple files."""
        # Create some test files
        file1 = os.path.join(self.test_dir, "file1.txt")
        file2 = os.path.join(self.test_dir, "file2.log")
        subdir = os.path.join(self.test_dir, "subdir")
        os.makedirs(subdir)
        file3 = os.path.join(subdir, "file3.txt")

        with open(file1, "w") as f:
            f.write("file1")
        with open(file2, "w") as f:
            f.write("file2")
        with open(file3, "w") as f:
            f.write("file3")

        # Test non-recursive
        result = FileSystemManager.batch_operation(
            self.test_dir, lambda p: p, extensions=(".txt",), recursive=False
        )
        self.assertEqual(sorted([os.path.basename(p) for p in result]), ["file1.txt", "source.txt"])

        # Test recursive
        result = FileSystemManager.batch_operation(
            self.test_dir, lambda p: p, extensions=(".txt",), recursive=True
        )
        self.assertEqual(sorted([os.path.basename(p) for p in result]), ["file1.txt", "file3.txt", "source.txt"])

    # Root ignores directory permission bits, so a read-only directory does
    # not raise PermissionError when the suite runs as root (e.g. in a VM).
    @unittest.skipIf(
        getattr(os, "geteuid", lambda: 1)() == 0,
        "running as root: permission bits are not enforced",
    )
    def test_copy_file_permission_denied(self):
        """Test that copy_file raises PermissionError for a read-only directory."""
        read_only_dir = os.path.join(self.test_dir, "read_only")
        os.makedirs(read_only_dir)
        os.chmod(read_only_dir, 0o555)  # Read and execute permissions only

        try:
            with self.assertRaises(PermissionError):
                FileSystemManager.copy_file(self.source_file, read_only_dir)
        finally:
            os.chmod(read_only_dir, 0o755)

    @unittest.skipIf(
        getattr(os, "geteuid", lambda: 1)() == 0,
        "running as root: permission bits are not enforced",
    )
    def test_move_file_permission_denied(self):
        """Test that move_file raises PermissionError for a read-only directory."""
        read_only_dir = os.path.join(self.test_dir, "read_only")
        os.makedirs(read_only_dir)
        os.chmod(read_only_dir, 0o555)  # Read and execute permissions only

        try:
            with self.assertRaises(PermissionError):
                FileSystemManager.move_file(self.source_file, read_only_dir)
        finally:
            os.chmod(read_only_dir, 0o755)

class TestFileNamingManager(unittest.TestCase):

    @patch('os.path.exists')
    def test_resolve_conflict_no_conflict(self, mock_exists):
        """Test resolve_conflict returns the original path when no file exists."""
        mock_exists.return_value = False
        path = '/tmp/file.txt'
        result = FileNamingManager.resolve_conflict(path)
        self.assertEqual(result, path)
        mock_exists.assert_called_once_with(path)

    @patch('os.path.exists')
    def test_resolve_conflict_single_conflict(self, mock_exists):
        """Test resolve_conflict returns '_1' suffix when one file exists."""
        mock_exists.side_effect = [True, False]
        path = '/tmp/file.txt'
        expected_path = '/tmp/file_1.txt'
        result = FileNamingManager.resolve_conflict(path)
        self.assertEqual(result, expected_path)
        self.assertEqual(mock_exists.call_count, 2)

    @patch('os.path.exists')
    def test_resolve_conflict_multiple_conflicts(self, mock_exists):
        """Test resolve_conflict returns the next available number suffix."""
        mock_exists.side_effect = [True, True, False]
        path = '/tmp/file.txt'
        expected_path = '/tmp/file_2.txt'
        result = FileNamingManager.resolve_conflict(path)
        self.assertEqual(result, expected_path)
        self.assertEqual(mock_exists.call_count, 3)

    @patch('os.path.exists')
    def test_resolve_conflict_fail_strategy(self, mock_exists):
        """Test the 'fail' strategy raises FileExistsError."""
        mock_exists.return_value = True
        with self.assertRaises(FileExistsError):
            FileNamingManager.resolve_conflict('/tmp/file.txt', on_conflict='fail')

    @patch('time.strftime')
    @patch('os.path.exists')
    def test_resolve_conflict_timestamp_strategy_with_collision(self, mock_exists, mock_time):
        """Test the 'timestamp' strategy handles collisions by appending a number."""
        # Simulate that the first timestamped file already exists
        mock_exists.side_effect = [True, True, False]
        mock_time.return_value = "20231027123456"

        path = '/tmp/file.txt'
        # The expected path should have a '_1' suffix after the timestamp
        expected_path = '/tmp/file_20231027123456_1.txt'

        result = FileNamingManager.resolve_conflict(path, on_conflict='timestamp_suffix')

        self.assertEqual(result, expected_path)
        # os.path.exists should be called for the original path, the first timestamped path, and the final suffixed path
        self.assertEqual(mock_exists.call_count, 3)

    @patch('os.path.exists')
    @patch('logging.info')
    def test_resolve_conflict_logs_resolution(self, mock_logging_info, mock_exists):
        """Test that a log event is emitted when a conflict is resolved."""
        mock_exists.side_effect = [True, False]
        path = '/tmp/file.txt'
        expected_path = '/tmp/file_1.txt'

        FileNamingManager.resolve_conflict(path)

        mock_logging_info.assert_called_once_with(
            "File conflict resolved: path=%s strategy=%s new_path=%s",
            path,
            'number_suffix',
            expected_path
        )

    @patch('builtins.open', side_effect=PermissionError)
    @patch('logging.error')
    def test_restore_from_map_permission_error(self, mock_logging_error, mock_open):
        """Test restore_from_map handles PermissionError and logs an error."""
        directory = '/tmp/test_dir'
        map_path = '/tmp/test_dir/file_map.json'

        FileNamingManager.restore_from_map(directory, map_path)

        mock_logging_error.assert_called_once_with(
            "Failed to restore filenames: permission denied for map file at %s.",
            map_path
        )

    def test_restore_from_map_malformed_json_not_dict(self):
        """
        🛡️ Aegis: Test that restore_from_map handles a map file that is valid
        JSON but not a dictionary (e.g., a list). This prevents a crash from
        an AttributeError when the strategy tries to call `.items()`.
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            map_path = os.path.join(temp_dir, 'file_map.json')

            # Create a map file containing a JSON list, not an object
            with open(map_path, 'w') as f:
                f.write('["item1", "item2"]')

            # Use assertLogs to capture logging output from the root logger,
            # as the static method uses the default logger.
            with self.assertLogs(level='ERROR') as cm:
                FileNamingManager.restore_from_map(temp_dir, map_path)
                self.assertEqual(len(cm.output), 1)
                self.assertIn(
                    "map file at {} is not a valid JSON object (dictionary)".format(map_path),
                    cm.output[0]
                )


if __name__ == "__main__":
    unittest.main()

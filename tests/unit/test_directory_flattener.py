import os
import tempfile
import unittest
from unittest.mock import patch

from utils import directory_flattener


class TestDirectoryFlattener(unittest.TestCase):
    @patch("utils.directory_flattener.run_batch_operation")
    @patch("utils.directory_flattener.messagebox.showerror")
    def test_flatten_directory_none_shows_error(self, mock_showerror, mock_run_batch):
        directory_flattener.flatten_directory(None)
        mock_showerror.assert_called_once_with("Error", "Invalid directory path.")
        mock_run_batch.assert_not_called()

    @patch("utils.directory_flattener.run_batch_operation")
    @patch("utils.directory_flattener.messagebox.showerror")
    def test_flatten_directory_missing_path_shows_error(self, mock_showerror, mock_run_batch):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = os.path.join(tmpdir, "missing")
            directory_flattener.flatten_directory(missing)
        mock_showerror.assert_called_once_with("Error", "Invalid directory path.")
        mock_run_batch.assert_not_called()

    @patch("utils.directory_flattener.messagebox.showinfo")
    @patch("utils.directory_flattener.FileSystemManager.remove_empty_dirs")
    @patch("utils.directory_flattener.run_batch_operation")
    def test_flatten_directory_valid_dir_runs_batch_and_cleanup(
        self, mock_run_batch, mock_remove_empty, mock_showinfo
    ):
        with tempfile.TemporaryDirectory() as tmpdir:
            directory_flattener.flatten_directory(tmpdir, categorize=True, prefix_style="short")
            expected = os.path.realpath(tmpdir)
            mock_run_batch.assert_called_once()
            self.assertEqual(mock_run_batch.call_args.args[0], expected)
            mock_remove_empty.assert_called_once_with(expected)
            mock_showinfo.assert_called_once_with("Success", "Directory flattened.")


if __name__ == "__main__":
    unittest.main()

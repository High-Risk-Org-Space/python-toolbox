
import os
import unittest
from unittest.mock import patch, MagicMock
from core.media import MediaProcessor
from core.filesystem import FileNamingManager

class TestMediaSafety(unittest.TestCase):
    def setUp(self):
        self.directory = "test_safety_dir"
        os.makedirs(self.directory, exist_ok=True)

    def tearDown(self):
        import shutil
        if os.path.exists(self.directory):
            shutil.rmtree(self.directory)

    @patch('core.media._run_command')
    @patch('core.media._check_command_exists')
    def test_convert_video_uses_conflict_resolution(self, mock_check, mock_run):
        """
        Verify that convert_video uses conflict resolution and does not
        overwrite existing files.
        """
        input_file = os.path.join(self.directory, "movie.mkv")
        output_file = os.path.join(self.directory, "movie.mp4")

        # Create 'existing' output file
        with open(output_file, "w") as f:
            f.write("original content")

        # Run conversion
        MediaProcessor.convert_video(input_file, output_format="mp4")

        # Verify that _run_command was called with a SUFFIXED path
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]

        # The last argument is the output path
        actual_output_path = cmd[-1]
        expected_suffix = "_1.mp4"
        self.assertTrue(actual_output_path.endswith(expected_suffix),
                        f"Expected output path to end with {expected_suffix}, got {actual_output_path}")

    @patch('core.media._run_command')
    @patch('core.media._check_command_exists')
    @patch('core.patterns.iter_files')
    def test_batch_convert_skips_same_format(self, mock_iter_files, mock_check, mock_run):
        """
        Verify that batch_convert skips files that are already in the target format.
        """
        mock_iter_files.return_value = [
            os.path.join(self.directory, "already.mp4")
        ]

        MediaProcessor.batch_convert(self.directory, "video", output_format="mp4")

        # It should NOT have called _run_command at all
        mock_run.assert_not_called()

if __name__ == "__main__":
    unittest.main()

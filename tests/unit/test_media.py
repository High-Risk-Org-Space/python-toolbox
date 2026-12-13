import unittest
from unittest.mock import patch, MagicMock
import logging
import os
import ffmpeg
from core.media import (
    MediaProcessor,
    _check_command_exists,
    MediaProcessingError,
    ImageScaler,
    ImageCenterCropper
)
from PIL import Image

class TestMediaProcessor(unittest.TestCase):
    @patch('shutil.which', return_value=None)
    def test_check_command_exists_raises_error(self, mock_which):
        """
        Verify that _check_command_exists raises FileNotFoundError when a command is not found.
        """
        with self.assertRaises(FileNotFoundError):
            _check_command_exists('non_existent_command')

    @patch('shutil.which', return_value=None)
    def test_ffmpeg_strategy_fails_on_init_if_command_missing(self, mock_which):
        """
        Verify that the unified FFmpegStrategy fails at initialization if the
        ffmpeg command is not found.
        """
        from core.media import FFmpegStrategy

        with self.assertRaisesRegex(FileNotFoundError, "'ffmpeg' is not installed"):
            FFmpegStrategy()

    @patch('shutil.which', return_value=None)
    def test_cwebp_strategy_fails_on_init_if_command_missing(self, mock_which):
        """
        BUG: Verify CWebpStrategy fails at initialization, not execution.
        Ensures the check for `cwebp` happens on object creation.
        """
        from core.media import CWebpStrategy
        with self.assertRaisesRegex(FileNotFoundError, "'cwebp' is not installed"):
            CWebpStrategy()
    @patch('core.patterns.iter_files', return_value=['dummy/file.mkv'])
    @patch('core.media.MediaProcessor.convert_video', side_effect=Exception("Conversion failed"))
    @patch('logging.error')
    def test_batch_convert_logs_errors_using_logging(self, mock_logging_error, mock_convert_video, mock_iter_files):
        """Test that batch_convert logs errors using logging.error instead of print."""
        MediaProcessor.batch_convert(directory='dummy', conversion_type='video', output_format='mp4')
        mock_logging_error.assert_called_once()

    @patch('core.media._check_command_exists', side_effect=FileNotFoundError("ffmpeg not found"))
    def test_media_operations_raise_media_processing_error_on_missing_command(self, mock_check_command):
        """
        🛡️ Aegis: Verify media operations raise MediaProcessingError on missing command.
        This test confirms that when an external dependency (like ffmpeg) is
        missing, the factory catches the `FileNotFoundError` and re-raises it as a
        `MediaProcessingError`. This ensures the application can gracefully handle
        the misconfiguration instead of crashing.
        """
        with self.assertRaisesRegex(MediaProcessingError, "ffmpeg not found"):
            MediaProcessor.convert_video('dummy.mp4')
        with self.assertRaisesRegex(MediaProcessingError, "ffmpeg not found"):
            MediaProcessor.convert_audio('dummy.mp3')
        with self.assertRaisesRegex(MediaProcessingError, "ffmpeg not found"):
            MediaProcessor.trim_media('dummy.mp4', 'dummy_out.mp4', 0, 1)

    @patch('core.media._check_command_exists', side_effect=FileNotFoundError("cwebp not found"))
    def test_image_conversion_raises_media_processing_error_on_missing_command(self, mock_check_command):
        """
        🛡️ Aegis: Verify image conversion raises MediaProcessingError on missing command.
        This test is similar to the one above but specifically targets the `cwebp`
        dependency to ensure the error handling is consistent across different
        external tools.
        """
        with self.assertRaisesRegex(MediaProcessingError, "cwebp not found"):
            MediaProcessor.convert_image('dummy.png', output_format='webp')

    @patch('core.patterns.iter_files', return_value=['dummy/file.mp4'])
    @patch('core.media.MediaProcessor.trim_media', side_effect=Exception("Trim failed"))
    @patch('logging.error')
    def test_batch_trim_logs_errors_using_logging(self, mock_logging_error, mock_trim_media, mock_iter_files):
        """Test that batch_trim logs errors using logging.error instead of print."""
        MediaProcessor.batch_trim(directory='dummy', start=0, end=1)
        mock_logging_error.assert_called_once()

    @patch('logging.error')
    @patch('core.filesystem.FileSystemManager.remove_file')
    @patch('core.media.MediaProcessor.convert_subtitle', autospec=True)
    @patch('core.patterns.iter_files', return_value=['dummy/file.lrc'])
    def test_batch_convert_subtitle_handles_kwargs(self, mock_iter_files, mock_converter, mock_remove_file, mock_logging_error):
        """
        Verify that batch_convert for subtitles correctly passes kwargs
        to the underlying converter.
        """
        MediaProcessor.batch_convert(
            directory='dummy',
            conversion_type='subtitle',
            remove_original=True,
            output_format='vtt'
        )

        mock_logging_error.assert_not_called()

        # Verify the converter was called correctly, WITH the extra kwargs.
        mock_converter.assert_called_once_with(
            'dummy/file.lrc',
            timeout=None,
            remove_original=True,
            output_format='vtt'
        )

        # Verify that remove_file was called since remove_original=True
        mock_remove_file.assert_called_once_with('dummy/file.lrc')

    @patch('PIL.Image.open', side_effect=IOError("File not found"))
    @patch('logging.error')
    def test_pillow_strategy_handles_ioerror(self, mock_logging_error, mock_image_open):
        """
        Test that PillowStrategy handles IOError and logs the correct error.
        """
        from core.media import MediaProcessingError
        # Since the PIL import is local, we need to ensure the module is loaded for patching
        from PIL import Image

        input_path = 'dummy.png'
        with self.assertRaises(MediaProcessingError):
            MediaProcessor.convert_image(input_path, output_format='jpg')

        # Get the expected absolute path for the assertion
        expected_path = os.path.abspath(input_path)

        # Get the actual call arguments from the mock
        actual_call_args = mock_logging_error.call_args[0]

        # Perform the assertion on each argument
        self.assertEqual(actual_call_args[0], "Pillow failed due to a file error for %s: %s")
        self.assertEqual(actual_call_args[1], expected_path)
        self.assertIsInstance(actual_call_args[2], IOError)
        self.assertEqual(str(actual_call_args[2]), "File not found")

    @patch('core.media._check_command_exists')
    @patch('core.media._run_command')
    def test_cwebp_strategy_validates_quality(self, mock_run_command, mock_check_command):
        """
        Verify that CWebpStrategy raises ValueError for invalid quality values.
        """
        with self.assertRaisesRegex(ValueError, "Image quality for WebP must be an integer between 0 and 100."):
            MediaProcessor.convert_image('dummy.png', output_format='webp', quality=-1)

        with self.assertRaisesRegex(ValueError, "Image quality for WebP must be an integer between 0 and 100."):
            MediaProcessor.convert_image('dummy.png', output_format='webp', quality=101)

        with self.assertRaisesRegex(ValueError, "Image quality for WebP must be an integer between 0 and 100."):
            MediaProcessor.convert_image('dummy.png', output_format='webp', quality='invalid')

        # Verify that a valid quality value does NOT raise an exception
        try:
            MediaProcessor.convert_image('dummy.png', output_format='webp', quality=80)
        except ValueError:
            self.fail("CWebpStrategy raised ValueError for a valid quality value.")

        # Check that the command was called with the correct quality value
        mock_run_command.assert_called_once()
        cmd_list = mock_run_command.call_args[0][0]
        self.assertIn('-q', cmd_list)
        self.assertIn('80', cmd_list)

    @patch('core.media.open', side_effect=OSError("Permission denied"))
    @patch('logging.error')
    def test_lrc_to_vtt_strategy_handles_oserror(self, mock_logging_error, mock_open):
        """
        🛡️ Aegis: Verify LrcToVttStrategy is resilient to file I/O errors.
        This test ensures that if an OSError occurs during file handling (e.g.,
        due to missing file or permissions), the strategy catches it, logs a
        specific error message, and re-raises it as a MediaProcessingError. This
        prevents the application from crashing on file access issues.
        """
        from core.media import MediaProcessingError
        input_path = 'test.lrc'
        # FIX: The application normalizes the path, so the test must assert
        # against the absolute path to match the error message.
        abs_input_path = os.path.abspath(input_path)
        expected_error_regex = f"Subtitle conversion failed for {abs_input_path}"

        with self.assertRaisesRegex(MediaProcessingError, expected_error_regex):
            MediaProcessor.convert_subtitle(input_path, output_format='vtt')

        # Verify that the specific error was logged
        mock_logging_error.assert_called_once()
        log_args = mock_logging_error.call_args[0]
        self.assertIn("File operation error during LRC to VTT conversion", log_args[0])
        self.assertIn(abs_input_path, log_args[1])
        self.assertIsInstance(log_args[2], OSError)

    @patch('logging.error')
    def test_lrc_to_vtt_strategy_handles_encoding_error(self, mock_logging_error):
        """
        🛡️ Aegis: Verify LrcToVttStrategy is resilient to file encoding errors.
        This test ensures that if an LRC file is not UTF-8 encoded, the
        strategy catches the UnicodeDecodeError, logs a specific error, and
        re-raises it as a MediaProcessingError, preventing a batch crash.
        """
        from core.media import MediaProcessingError
        import tempfile

        # Create a temporary file with non-UTF-8 content (UTF-16)
        content = "This is a test".encode('utf-16')

        # Use a temporary file to avoid cluttering the filesystem
        with tempfile.NamedTemporaryFile(delete=False, suffix=".lrc") as tmp:
            tmp.write(content)
            input_path = tmp.name

        try:
            abs_input_path = os.path.abspath(input_path)
            expected_error_regex = f"Subtitle conversion failed for {abs_input_path} due to an encoding error."

            with self.assertRaisesRegex(MediaProcessingError, expected_error_regex):
                MediaProcessor.convert_subtitle(input_path, output_format='vtt')

            # Verify that the specific error was logged
            mock_logging_error.assert_called_once()
            log_args = mock_logging_error.call_args[0]
            self.assertIn("Encoding error during LRC to VTT conversion", log_args[0])
            self.assertEqual(log_args[1], abs_input_path)
            self.assertIsInstance(log_args[2], UnicodeDecodeError)
        finally:
            # Clean up the temporary file
            os.remove(input_path)

    @patch('core.media._check_command_exists')
    @patch('core.media._run_command')
    def test_trim_media_with_end_time_zero(self, mock_run_command, mock_check_command):
        """
        🐞 Glitch: Verify trim_media with end=0 trims to the end of the file.
        This test ensures that when the `end` parameter is 0, the `-to` argument
        is omitted from the FFmpeg command, correctly signaling to trim to the end.
        """
        MediaProcessor.trim_media('dummy.mp4', 'dummy_out.mp4', start=10, end=0)

        # Verify that _run_command was called
        mock_run_command.assert_called_once()
        # Get the command list from the call arguments
        cmd_list = mock_run_command.call_args[0][0]

        # Assert that '-to' is NOT in the command list
        self.assertNotIn('-to', cmd_list)

    @patch('ffmpeg.probe', side_effect=IOError("File not found"))
    @patch('logging.error')
    def test_get_media_info_logs_ioerror_message(self, mock_logging_error, mock_probe):
        """
        🐞 Glitch: Verify _get_media_info logs the exception message, not the object.
        This test ensures that when an IOError occurs, the logged error contains
        a string representation of the exception, making the logs useful for debugging.
        """
        MediaProcessor._get_media_info('non_existent_file.mp4')

        mock_logging_error.assert_called_once()
        log_args = mock_logging_error.call_args[0]
        # The logged error should be a string representation of the exception
        self.assertEqual(
            "ffprobe failed for %s. Error: %s",
            log_args[0]
        )
        self.assertEqual(
            os.path.abspath('non_existent_file.mp4'),
            log_args[1]
        )
        self.assertEqual("File not found", str(log_args[2]))

    @patch('ffmpeg.probe', side_effect=ffmpeg.Error("mock ffmpeg error", stdout=b"", stderr=b"mock stderr"))
    def test_get_media_info_handles_non_media_files_gracefully(self, mock_probe):
        """
        🛡️ Aegis: Verify _get_media_info handles non-media files gracefully.
        This test ensures that ffprobe is not called for unsupported file types
        (e.g., .txt), preventing crashes in batch operations. The function should
        return a default value (an empty dictionary) without raising an error.
        """
        # Create a dummy non-media file
        with open("dummy.txt", "w") as f:
            f.write("this is not a media file")

        # Call the function with the non-media file
        result = MediaProcessor._get_media_info('dummy.txt')

        # Assert that the function returns an empty dict and does not call probe
        self.assertEqual(result, {})
        mock_probe.assert_not_called()

        # Clean up the dummy file
        os.remove("dummy.txt")


    @patch('core.media._check_command_exists')
    @patch('core.media._run_command')
    def test_unified_ffmpeg_strategy_builds_correct_commands(self, mock_run_command, mock_check_command):
        """
        Verify that the unified FFmpegStrategy correctly builds commands for
        video conversion, audio conversion, and trimming.
        """
        # Test video conversion
        input_video = 'dummy.mp4'
        output_video = 'dummy.avi'
        abs_input_video = os.path.abspath(input_video)
        abs_output_video = os.path.abspath(os.path.splitext(input_video)[0] + '.avi')
        MediaProcessor.convert_video(input_video, output_format='avi', codec='libx264')
        expected_video_cmd = ['ffmpeg', '-y', '-i', abs_input_video, '-c:v', 'libx264', abs_output_video]
        mock_run_command.assert_called_with(expected_video_cmd, abs_input_video, "ffmpeg", timeout=60)

        # Test audio conversion
        input_audio = 'dummy.mp3'
        output_audio = 'dummy.wav'
        abs_input_audio = os.path.abspath(input_audio)
        abs_output_audio = os.path.abspath(os.path.splitext(input_audio)[0] + '.wav')
        MediaProcessor.convert_audio(input_audio, output_format='wav', bitrate='192k')
        expected_audio_cmd = ['ffmpeg', '-y', '-i', abs_input_audio, '-b:a', '192k', abs_output_audio]
        mock_run_command.assert_called_with(expected_audio_cmd, abs_input_audio, "ffmpeg", timeout=60)

        # Test trimming
        input_trim = 'dummy.mkv'
        output_trim = 'dummy_out.mkv'
        abs_input_trim = os.path.abspath(input_trim)
        abs_output_trim = os.path.abspath(output_trim)
        MediaProcessor.trim_media(input_trim, output_trim, start=10, end=20, remove_metadata=True)
        expected_trim_cmd = ['ffmpeg', '-y', '-i', abs_input_trim, '-ss', '10', '-to', '20', '-c', 'copy', '-map_metadata', '-1', abs_output_trim]
        mock_run_command.assert_called_with(expected_trim_cmd, abs_input_trim, "ffmpeg", timeout=60)

    @patch('core.media._check_command_exists')
    @patch('core.media._run_command')
    def test_ffmpeg_strategy_flags_for_audio_and_video(self, mock_run_command, mock_check_command):
        """
        🐞 Glitch: Verify that FFmpegStrategy uses correct flags for audio and video.
        Ensures -c:a/-b:a are used for audio and -c:v/-b:v are used for video.
        """
        # 1. Test audio conversion with codec and bitrate
        input_audio = 'test.mp3'
        abs_input_audio = os.path.abspath(input_audio)
        abs_output_audio = os.path.abspath('test.m4a')
        MediaProcessor.convert_audio(input_audio, output_format='m4a', codec='aac', bitrate='128k')

        audio_cmd = mock_run_command.call_args[0][0]
        self.assertIn('-c:a', audio_cmd)
        self.assertIn('aac', audio_cmd)
        self.assertIn('-b:a', audio_cmd)
        self.assertIn('128k', audio_cmd)
        self.assertNotIn('-c:v', audio_cmd)
        self.assertNotIn('-b:v', audio_cmd)

        # 2. Test video conversion with codec and bitrate
        mock_run_command.reset_mock()
        input_video = 'test.mp4'
        abs_input_video = os.path.abspath(input_video)
        abs_output_video = os.path.abspath('test.mkv')
        MediaProcessor.convert_video(input_video, output_format='mkv', codec='libx264', bitrate='2M')

        video_cmd = mock_run_command.call_args[0][0]
        self.assertIn('-c:v', video_cmd)
        self.assertIn('libx264', video_cmd)
        self.assertIn('-b:v', video_cmd)
        self.assertIn('2M', video_cmd)
        self.assertNotIn('-c:a', video_cmd)
        self.assertNotIn('-b:a', video_cmd)


class TestImageProcessors(unittest.TestCase):
    """Tests the image processing pipeline components."""

    def test_image_scaler(self):
        """Verify that ImageScaler correctly scales an image."""
        scaler = ImageScaler(size=100)
        # Create a dummy image
        img = Image.new('RGB', (200, 400))
        processed_img = scaler.process(img)
        self.assertEqual(processed_img.size, (100, 200))

    def test_image_center_cropper(self):
        """Verify that ImageCenterCropper correctly crops an image."""
        cropper = ImageCenterCropper(size=100)
        # Create a dummy image
        img = Image.new('RGB', (200, 200))
        processed_img = cropper.process(img)
        self.assertEqual(processed_img.size, (100, 100))


class TestImageProcessingStrategy(unittest.TestCase):
    """Tests the ImageProcessingStrategy class."""

    def setUp(self):
        self.input_dir = 'test_input_strategy'
        self.output_dir = 'test_output_strategy'
        os.makedirs(self.input_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)
        self.test_image = os.path.join(self.input_dir, 'test.jpg')
        Image.new('RGB', (100, 100)).save(self.test_image)

    def tearDown(self):
        import shutil
        if os.path.exists(self.input_dir):
            shutil.rmtree(self.input_dir)
        if os.path.exists(self.output_dir):
            shutil.rmtree(self.output_dir)

    @patch('core.media.optimize_png')
    def test_image_processing_strategy_execution(self, mock_optimize):
        """Verify that ImageProcessingStrategy processes and saves an image."""
        from core.media import ImageProcessingStrategy, ImageScaler

        pipeline = [ImageScaler(size=50)]
        strategy = ImageProcessingStrategy(
            input_dir=self.input_dir,
            output_dir=self.output_dir,
            pipeline=pipeline,
            optimize=True
        )

        result_path = strategy.execute(self.test_image)

        # Verify result path (it will be absolute due to normalize_path in Strategy)
        expected_output = os.path.join(os.path.abspath(self.output_dir), 'test.png')
        self.assertEqual(result_path, expected_output)

        # Verify file exists
        self.assertTrue(os.path.exists(result_path))

        # Verify image was processed (scaled)
        with Image.open(result_path) as img:
            self.assertEqual(img.size, (50, 50))

        # Verify optimization was called
        mock_optimize.assert_called_once_with(result_path)

    @patch('core.media.optimize_png')
    def test_image_processing_strategy_without_optimization(self, mock_optimize):
        """Verify that ImageProcessingStrategy respects the optimize flag."""
        from core.media import ImageProcessingStrategy

        strategy = ImageProcessingStrategy(
            input_dir=self.input_dir,
            output_dir=self.output_dir,
            pipeline=[],
            optimize=False
        )

        result_path = strategy.execute(self.test_image)
        self.assertTrue(os.path.exists(result_path))

        # Verify optimization was NOT called
        mock_optimize.assert_not_called()

    @patch('shutil.which', return_value='/usr/bin/optipng')
    @patch('core.media._run_command')
    def test_optimize_png_calls_run_command(self, mock_run_command, mock_which):
        """Verify that optimize_png correctly calls _run_command."""
        from core.media import optimize_png

        file_path = 'test.png'
        optimize_png(file_path, iterations=1)

        mock_run_command.assert_called_once()
        cmd = mock_run_command.call_args[0][0]
        self.assertEqual(cmd, ['optipng', '-o7', file_path])

    @patch('shutil.which', return_value=None)
    @patch('logging.warning')
    def test_optimize_png_skips_if_not_installed(self, mock_warning, mock_which):
        """Verify that optimize_png skips if optipng is not installed."""
        from core.media import optimize_png

        file_path = 'test.png'
        optimize_png(file_path)

        mock_warning.assert_called_with(f"optipng is not installed. Skipping advanced optimization for {file_path}.")


if __name__ == "__main__":
    unittest.main()

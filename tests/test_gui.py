import unittest
from unittest.mock import patch, MagicMock
import os
import sys

# 🐞 Glitch: Mock the customtkinter module to prevent ImportError in headless CI.
# We create a mock module with dummy classes for CTk and CTkFrame. This allows
# GUI classes like App and BaseFrame to inherit from real (though empty) classes,
# preserving their methods and allowing __init__ to be patched.
mock_ctk = MagicMock()
class DummyCTk:
    pass
class DummyCTkFrame:
    def __init__(self, parent, **kwargs): pass
    def pack(self, **kwargs): pass
    def winfo_children(self): return []
    def bind(self, event, func, add): pass
mock_ctk.CTk = DummyCTk
mock_ctk.CTkFrame = DummyCTkFrame
sys.modules['customtkinter'] = mock_ctk

# Add the root directory to the Python path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from utils.gui import App, ChromeAutofillFrame, ImageDownloaderFrame, MediaConverterFrame, SiteCrawlerFrame

class TestGui(unittest.TestCase):
    # 🐞 Glitch: We must patch `App.__init__` again. With the stable mock, `App` is no longer a mock
    # itself, so we need to prevent its initializer from running any real GUI code.
    @patch('utils.gui.App.__init__', lambda x: None)
    @patch('utils.gui.ChromeAutofillFrame.__init__', lambda x, y: None)
    @patch('subprocess.Popen')
    def test_install_dependencies_pip_not_found(self, mock_popen):
        """
        Tests that a FileNotFoundError is handled gracefully if pip is not found.
        """
        # 🐞 Glitch: Simulate the error and set up a mock handler to verify it's called.
        mock_popen.side_effect = FileNotFoundError("pip not found")

        # Create an instance of the frame (parent is a mock)
        parent_mock = MagicMock()
        frame = ChromeAutofillFrame(parent_mock)
        frame.parent = parent_mock # 🐞 Glitch: The mock needs a `parent` attribute for the code under test.
        frame.handle_error = MagicMock() # Mock the error handler
        frame.dep_button = MagicMock()
        frame.dep_button.configure = MagicMock()
        frame.logger = MagicMock()

        # Call the method that should trigger the error
        frame._install_dependencies_task()

        # 🐞 Glitch: Verify that the error was logged and the user-facing handler was called.
        frame.logger.error.assert_called_with("The 'pip' command was not found. Please ensure Python is correctly installed and in your system's PATH.")
        frame.handle_error.assert_called_once_with("Could not find 'pip'. Is Python installed and in your PATH?")

    @patch('utils.gui.App.__init__', lambda x: None)
    def test_menu_generation(self):
        """
        Tests that the menu is generated correctly with all expected items.
        """
        # Mock the get_functions method to return a predefined list of functions
        mock_functions = [
            {"function_name": "image_processor", "description": "Process images"},
            {"function_name": "media_converter", "description": "Convert media files"},
            {"function_name": "media_trimmer", "description": "Trim media files"},
            {"function_name": "file_copier", "description": "Copy files"},
            {"function_name": "directory_flattener", "description": "Flatten directories"},
            {"function_name": "file_operations", "description": "Perform file operations"},
            {"function_name": "hash_manipulation", "description": "Manipulate file hashes"},
            {"function_name": "security_scanner", "description": "Scan for security vulnerabilities"},
            {"function_name": "chrome_spreadsheet_autofilling", "description": "Automate Chrome spreadsheet filling"},
        ]

        with patch('utils.gui.get_functions', return_value=mock_functions):
            app = App()

            # Manually set up the parts of __init__ that we need to test
            app.categories = {
                "Media Tools": ["image_processor", "media_converter", "media_trimmer"],
                "File Management": ["file_copier", "directory_flattener", "file_operations", "hash_manipulation"],
                "Security": ["security_scanner"],
                "Automation": ["chrome_spreadsheet_autofilling"]
            }
            app.organized_functions = {}

            # Call the method we want to test
            app.organize_functions()

            # Check that the organized_functions dictionary is populated correctly
            self.assertIn("Media Tools", app.organized_functions)
            self.assertIn("File Management", app.organized_functions)
            self.assertIn("Security", app.organized_functions)
            self.assertIn("Automation", app.organized_functions)

            self.assertEqual(len(app.organized_functions["Media Tools"]), 3)
            self.assertEqual(len(app.organized_functions["File Management"]), 4)
            self.assertEqual(len(app.organized_functions["Security"]), 1)
            self.assertEqual(len(app.organized_functions["Automation"]), 1)

    @patch('utils.gui.MediaConverterFrame.__init__', lambda x, y: None)
    @patch('utils.gui.batch_convert')
    def test_media_converter_remove_original(self, mock_batch_convert):
        """
        Tests that the 'remove_original' option is passed correctly for all conversion types.
        """
        frame = MediaConverterFrame(MagicMock())
        frame.conversion_type = MagicMock()
        frame.conversion_type.get.return_value = 'video'
        frame.remove_original_checkbox = MagicMock()
        frame.remove_original_checkbox.get.return_value = True
        frame.path_entry = MagicMock()
        frame.path_entry.get.return_value = 'dummy_path'
        frame.include_subfolders_checkbox = MagicMock()
        frame.include_subfolders_checkbox.get.return_value = False
        frame.quality_entry = MagicMock()
        frame.quality_entry.get.return_value = ''
        frame.output_format_entry = MagicMock()
        frame.output_format_entry.get.return_value = ''
        frame.run_in_thread = lambda func, *args, **kwargs: func(*args, **kwargs)

        frame.convert()

        mock_batch_convert.assert_called_with('dummy_path', 'video', False, output_format='mp4', remove_original=True)

    @patch('utils.gui.SiteCrawlerFrame.__init__', lambda x, y: None)
    @patch('utils.gui.open_in_file_explorer')
    @patch('os.path.exists', return_value=True)
    def test_site_crawler_open_output_cross_platform(self, _mock_exists, mock_open):
        """Tests that SiteCrawlerFrame opens the output directory via the cross-platform helper."""
        frame = SiteCrawlerFrame(MagicMock())
        frame.output_entry = MagicMock()
        frame.output_entry.get.return_value = '/tmp/crawl_out'
        frame.handle_error = MagicMock()

        frame.open_output_folder()

        mock_open.assert_called_once()
        frame.handle_error.assert_not_called()

    @patch('utils.gui.ImageDownloaderFrame.__init__', lambda x, y: None)
    @patch('utils.gui.open_in_file_explorer')
    @patch('os.path.exists', return_value=True)
    def test_image_downloader_open_output_cross_platform(self, _mock_exists, mock_open):
        """Tests that ImageDownloaderFrame opens the output directory via the cross-platform helper."""
        frame = ImageDownloaderFrame(MagicMock())
        frame.downloader = None
        frame.output_entry = MagicMock()
        frame.output_entry.get.return_value = '/tmp/img_out'
        frame.analyze_entry = MagicMock()
        frame.analyze_entry.get.return_value = ''
        frame.handle_error = MagicMock()

        frame.open_output_folder()

        mock_open.assert_called_once()
        frame.handle_error.assert_not_called()

if __name__ == '__main__':
    unittest.main()

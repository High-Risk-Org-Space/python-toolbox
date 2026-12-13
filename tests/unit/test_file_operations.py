import os
import unittest
import logging
import tempfile
import shutil
from unittest.mock import patch, mock_open
from utils import file_operations

logger = logging.getLogger(__name__)

class TestFileOperations(unittest.TestCase):

    def setUp(self):
        """Set up a temporary directory for testing."""
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.test_dir)

    def test_calculate_checksum(self):
        """Test checksum calculation for a file."""
        mock_data = b"test data"
        expected_checksum = "916f0027a575074ce72a331777c3478d6513f786a591bd892da1a577bf2335f9" # SHA256 of "test data"
        
        logger.info("Testing calculate_checksum with mock data")
        with patch("builtins.open", mock_open(read_data=mock_data)):
            checksum = file_operations.calculate_checksum("dummy_path", algorithm="sha256")
            logger.info(f"Expected: {expected_checksum}, Got: {checksum}")
            self.assertEqual(checksum, expected_checksum)

    def test_verify_checksum_match(self):
        """Test verifying checksum when it matches."""
        logger.info("Testing verify_checksum (MATCH scenario)")
        with patch("utils.file_operations.calculate_checksum") as mock_calc:
            mock_calc.return_value = "correct_hash"
            result = file_operations.verify_checksum("dummy_path", "correct_hash")
            self.assertTrue(result)

    def test_verify_checksum_mismatch(self):
        """Test verifying checksum when it does not match."""
        logger.info("Testing verify_checksum (MISMATCH scenario)")
        with patch("utils.file_operations.calculate_checksum") as mock_calc:
            mock_calc.return_value = "wrong_hash"
            result = file_operations.verify_checksum("dummy_path", "correct_hash")
            self.assertFalse(result)

    @patch("utils.file_operations.messagebox.showinfo")
    def test_rename_pattern(self, mock_msg):
        """Test renaming files based on pattern using a real file system."""
        logger.info("Testing rename_pattern logic with real files")
        
        # Create a dummy file to rename
        old_file_path = os.path.join(self.test_dir, "file_old.txt")
        new_file_path = os.path.join(self.test_dir, "file_new.txt")
        with open(old_file_path, "w") as f:
            f.write("test")

        # Verify the initial state
        self.assertTrue(os.path.exists(old_file_path))
        self.assertFalse(os.path.exists(new_file_path))

        # Perform the rename operation
        file_operations.rename_pattern(self.test_dir, "old", "new")

        # Verify the final state
        self.assertFalse(os.path.exists(old_file_path))
        self.assertTrue(os.path.exists(new_file_path))

    @patch("utils.file_operations.messagebox.showinfo")
    def test_remove_files_by_pattern(self, mock_msg):
        """Test removing files based on pattern using a real file system."""
        logger.info("Testing remove_files_by_pattern logic with real files")

        # Create dummy files
        file_to_delete = os.path.join(self.test_dir, "delete_me.txt")
        file_to_keep = os.path.join(self.test_dir, "keep_me.txt")
        with open(file_to_delete, "w") as f:
            f.write("delete")
        with open(file_to_keep, "w") as f:
            f.write("keep")

        # Verify the initial state
        self.assertTrue(os.path.exists(file_to_delete))
        self.assertTrue(os.path.exists(file_to_keep))

        # Perform the remove operation
        file_operations.remove_files_by_pattern(self.test_dir, "delete")

        # Verify the final state
        self.assertFalse(os.path.exists(file_to_delete))
        self.assertTrue(os.path.exists(file_to_keep))

if __name__ == "__main__":
    unittest.main()

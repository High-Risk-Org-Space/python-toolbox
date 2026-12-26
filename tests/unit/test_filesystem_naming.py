import unittest
import os
import json
import shutil
from core.filesystem import FileNamingManager

class TestFileNamingManagerHashing(unittest.TestCase):

    def setUp(self):
        """Set up a temporary directory and files for testing."""
        self.test_dir = 'test_temp_dir'
        os.makedirs(self.test_dir, exist_ok=True)
        self.file1_path = os.path.join(self.test_dir, 'file1.txt')
        self.file2_path = os.path.join(self.test_dir, 'file2.img')
        with open(self.file1_path, 'w') as f:
            f.write('test1')
        with open(self.file2_path, 'w') as f:
            f.write('test2')

    def tearDown(self):
        """Clean up the temporary directory."""
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def test_add_hash_prefix_creates_map_and_renames_files(self):
        """Test that add_hash_prefix renames files and creates a correct mapping file."""
        # Act
        file_map = FileNamingManager.add_hash_prefix(self.test_dir)

        # Assert
        map_path = os.path.join(self.test_dir, 'file_map.json')
        self.assertTrue(os.path.exists(map_path))

        with open(map_path, 'r') as f:
            saved_map = json.load(f)

        self.assertEqual(len(saved_map), 2)
        self.assertEqual(saved_map, file_map)

        original_filenames = ['file1.txt', 'file2.img']
        new_filenames = os.listdir(self.test_dir)
        new_filenames.remove('file_map.json')

        self.assertEqual(len(new_filenames), 2)

        for new_name, old_name in saved_map.items():
            self.assertIn(old_name, original_filenames)
            self.assertTrue(os.path.exists(os.path.join(self.test_dir, new_name)))
            self.assertTrue(new_name.endswith(f'_{old_name}'))
            self.assertEqual(len(new_name.split('_')[0]), 8)

        self.assertFalse(os.path.exists(self.file1_path))
        self.assertFalse(os.path.exists(self.file2_path))

    def test_restore_from_map_restores_original_filenames(self):
        """Test that restore_from_map correctly restores the original filenames."""
        # Arrange
        map_path = os.path.join(self.test_dir, 'file_map.json')
        file_map = FileNamingManager.add_hash_prefix(self.test_dir)
        prefixed_files = list(file_map.keys())

        # Act
        FileNamingManager.restore_from_map(self.test_dir, map_path)

        # Assert
        self.assertTrue(os.path.exists(self.file1_path))
        self.assertTrue(os.path.exists(self.file2_path))

        for prefixed_file in prefixed_files:
            self.assertFalse(os.path.exists(os.path.join(self.test_dir, prefixed_file)))

    def test_restore_from_map_with_corrupted_map_file(self):
        """Test that restore_from_map handles a corrupted JSON map file gracefully."""
        # Arrange
        map_path = os.path.join(self.test_dir, 'file_map.json')
        with open(map_path, 'w') as f:
            f.write('this is not valid json')

        # Act & Assert
        with self.assertLogs(level='ERROR') as cm:
            FileNamingManager.restore_from_map(self.test_dir, map_path)
            # Check that the correct error message was logged
            self.assertIn(
                f"Failed to restore filenames: map file at {map_path} is corrupted.",
                cm.output[0]
            )

        # Assert that original files still exist, untouched
        self.assertTrue(os.path.exists(self.file1_path))
        self.assertTrue(os.path.exists(self.file2_path))


class TestFileNamingManagerAddPrefix(unittest.TestCase):

    def test_add_prefix_styles(self):
        self.assertEqual(FileNamingManager.add_prefix("doc.txt", "archive", "full"), "archive_doc.txt")
        self.assertEqual(FileNamingManager.add_prefix("doc.txt", "archive", "short"), "arc_doc.txt")
        self.assertEqual(FileNamingManager.add_prefix("doc.txt", "archive", "none"), "doc.txt")

    def test_add_prefix_empty_prefix_omits_leading_underscore(self):
        self.assertEqual(FileNamingManager.add_prefix("doc.txt", "", "full"), "doc.txt")
        self.assertEqual(FileNamingManager.add_prefix("doc.txt", "", "short"), "doc.txt")
        self.assertEqual(FileNamingManager.add_prefix("doc.txt", "", "none"), "doc.txt")

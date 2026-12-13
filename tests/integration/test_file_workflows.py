import os
import pytest
import logging
from unittest.mock import patch
from utils import file_operations

logger = logging.getLogger(__name__)

def test_checksum_workflow(tmp_path):
    """
    Integration test for creating a file, calculating checksum,
    and verifying it.
    """
    logger.info("Starting checksum workflow test")
    
    # 1. Create a test file
    test_file = tmp_path / "data.txt"
    test_file.write_text("integration test content")
    file_path = str(test_file)
    logger.info(f"Created test file at {file_path}")
    
    # 2. Calculate Checksum
    checksum = file_operations.calculate_checksum(file_path)
    logger.info(f"Calculated checksum: {checksum}")
    assert checksum is not None
    
    # 3. Verify Checksum
    logger.info("Verifying checksum matches...")
    assert file_operations.verify_checksum(file_path, checksum)
    
    logger.info("Verifying invalid checksum is rejected...")
    assert not file_operations.verify_checksum(file_path, "wrongchecksum")
    logger.info("Checksum workflow test completed successfully")

def test_batch_rename_workflow(tmp_path):
    """
    Integration test for batch renaming files.
    """
    logger.info("Starting batch rename workflow test")
    
    # 1. Setup files
    d = tmp_path / "rename_test"
    d.mkdir()
    (d / "test_1.txt").write_text("content")
    (d / "test_2.txt").write_text("content")
    (d / "other.log").write_text("content")
    logger.info(f"Created temporary directory with files: {os.listdir(d)}")
    
    # 2. Run rename operation
    # Note: rename_pattern shows a messagebox, which we need to mock even in integration 
    # if we don't want a UI popup blocking the test.
    logger.info("Executing rename_pattern operation (changing 'test' to 'renamed')")
    with patch("utils.file_operations.messagebox.showinfo"):
        file_operations.rename_pattern(str(d), "test", "renamed")
    
    # 3. Verify results
    logger.info("Verifying renamed files exist...")
    assert (d / "renamed_1.txt").exists()
    assert (d / "renamed_2.txt").exists()
    
    logger.info("Verifying original files are gone...")
    assert not (d / "test_1.txt").exists()
    
    logger.info("Verifying unrelated files are untouched...")
    assert (d / "other.log").exists()
    logger.info("Batch rename workflow test completed successfully")

def test_remove_workflow(tmp_path):
    """
    Integration test for removing files.
    """
    logger.info("Starting file removal workflow test")
    
    d = tmp_path / "remove_test"
    d.mkdir()
    (d / "temp_1.tmp").write_text("trash")
    (d / "important.doc").write_text("data")
    logger.info(f"Created files: {os.listdir(d)}")
    
    logger.info("Executing remove_files_by_pattern for '.tmp' files")
    with patch("utils.file_operations.messagebox.showinfo"):
        file_operations.remove_files_by_pattern(str(d), ".tmp")
        
    logger.info("Verifying target file is removed...")
    assert not (d / "temp_1.tmp").exists()
    
    logger.info("Verifying important file remains...")
    assert (d / "important.doc").exists()
    logger.info("File removal workflow test completed successfully")

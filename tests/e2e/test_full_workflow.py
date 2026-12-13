import os
import pytest
import logging
from utils import file_operations
from unittest.mock import patch

logger = logging.getLogger(__name__)

def test_user_file_management_scenario(tmp_path):
    """
    Simulate a user managing a directory of files:
    1. Cleaning up temp files.
    2. Renaming remaining files.
    3. Generating checksums for verification.
    """
    logger.info("Starting E2E User File Management Scenario")
    
    # Setup workspace
    workspace = tmp_path / "user_workspace"
    workspace.mkdir()
    
    # Create initial state
    (workspace / "draft_v1.txt").write_text("draft content")
    (workspace / "draft_v2.txt").write_text("draft content updated")
    (workspace / "temp_cache.tmp").write_text("garbage")
    (workspace / "image.png").write_text("binary data")
    
    workspace_path = str(workspace)
    logger.info(f"Initialized workspace at {workspace_path} with files: {os.listdir(workspace_path)}")
    
    # Step 1: User removes .tmp files
    logger.info("Step 1: Removing temporary files (.tmp)")
    with patch("utils.file_operations.messagebox.showinfo"):
        file_operations.remove_files_by_pattern(workspace_path, ".tmp")
    
    logger.info("Verifying cleanup...")
    assert not (workspace / "temp_cache.tmp").exists()
    assert (workspace / "draft_v1.txt").exists()
    
    # Step 2: User renames "draft" to "final"
    logger.info("Step 2: Renaming 'draft' files to 'final'")
    with patch("utils.file_operations.messagebox.showinfo"):
        file_operations.rename_pattern(workspace_path, "draft", "final")
        
    logger.info("Verifying renaming...")
    assert (workspace / "final_v1.txt").exists()
    assert (workspace / "final_v2.txt").exists()
    assert not (workspace / "draft_v1.txt").exists()
    
    # Step 3: User generates checksums for all files
    logger.info("Step 3: Generating batch checksums")
    with patch("utils.file_operations.messagebox.showinfo"):
        file_operations.batch_checksum(workspace_path)
        
    checksum_file = workspace / "checksums.txt"
    assert checksum_file.exists()
    
    content = checksum_file.read_text()
    logger.info(f"Checksum file content:\n{content}")
    assert "final_v1.txt" in content
    assert "image.png" in content
    
    logger.info("E2E Scenario completed successfully")

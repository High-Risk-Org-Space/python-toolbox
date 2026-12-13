import os
import time
import pytest
import logging
import threading
from unittest.mock import MagicMock, patch
from tests.security.honeypot_monitor import HoneyPotMonitor

logger = logging.getLogger(__name__)

class TestHoneyPotMonitor:
    
    @pytest.fixture
    def monitor(self, tmp_path):
        # Create a monitor instance using a temp directory
        decoy_dir = tmp_path / "decoys"
        log_file = tmp_path / "security.log"
        logger.info(f"Initialized HoneyPotMonitor fixture: dir={decoy_dir}, log={log_file}")
        return HoneyPotMonitor(str(decoy_dir), str(log_file))

    def test_create_decoys(self, monitor):
        logger.info("Testing decoy creation")
        monitor.create_decoys()
        
        logger.info("Verifying decoys exist...")
        assert os.path.exists(monitor.decoy_dir)
        assert os.path.exists(os.path.join(monitor.decoy_dir, "passwords.txt"))
        assert len(monitor.file_checksums) > 0
        logger.info(f"Created {len(monitor.file_checksums)} decoys successfully")

    def test_integrity_check_pass(self, monitor):
        logger.info("Testing integrity check (PASS scenario)")
        monitor.create_decoys()
        
        # Should not log anything
        with patch.object(monitor, 'log_tampering') as mock_log:
            monitor.check_integrity()
            mock_log.assert_not_called()
        logger.info("Integrity check passed (no tampering detected)")

    def test_detect_modification(self, monitor):
        logger.info("Testing tampering detection (MODIFICATION)")
        monitor.create_decoys()
        
        # Modify a file
        target = os.path.join(monitor.decoy_dir, "passwords.txt")
        logger.info(f"Simulating attack: Modifying {target}")
        with open(target, "a") as f:
            f.write("\nhacker was here")
            
        with patch.object(monitor, 'log_tampering') as mock_log:
            monitor.check_integrity()
            mock_log.assert_called_with('File modified: passwords.txt')
        logger.info("Tampering detected successfully")

    def test_detect_deletion(self, monitor):
        logger.info("Testing tampering detection (DELETION)")
        monitor.create_decoys()
        
        # Delete a file
        target = os.path.join(monitor.decoy_dir, "config.json")
        logger.info(f"Simulating attack: Deleting {target}")
        os.remove(target)
        
        with patch.object(monitor, 'log_tampering') as mock_log:
            monitor.check_integrity()
            mock_log.assert_called_with('File deleted: config.json')
        logger.info("Deletion detected successfully")

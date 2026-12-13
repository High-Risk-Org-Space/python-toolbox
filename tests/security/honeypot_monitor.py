import os
import time
import hashlib
import logging
import threading
from datetime import datetime

class HoneyPotMonitor:
    def __init__(self, decoy_dir, log_file="security_log.txt"):
        self.decoy_dir = decoy_dir
        self.log_file = log_file
        self.file_checksums = {}
        self.running = False
        
        # Configure logging
        logging.basicConfig(filename=self.log_file, level=logging.WARNING, 
                            format='%(asctime)s - %(message)s')

    def calculate_checksum(self, file_path):
        """Calculates SHA256 checksum of a file."""
        sha256_hash = hashlib.sha256()
        try:
            with open(file_path, "rb") as f:
                for byte_block in iter(lambda: f.read(4096), b""):
                    sha256_hash.update(byte_block)
            return sha256_hash.hexdigest()
        except FileNotFoundError:
            return None

    def create_decoys(self):
        """Creates decoy files in the specified directory."""
        if not os.path.exists(self.decoy_dir):
            os.makedirs(self.decoy_dir)
        
        decoys = {
            "passwords.txt": "admin:password123\nuser:secret",
            "config.json": '{"database": "production", "key": "12345-ABCDE"}',
            "secret_memo.docx": "CONFIDENTIAL: Project X details..."
        }
        
        for filename, content in decoys.items():
            path = os.path.join(self.decoy_dir, filename)
            with open(path, "w") as f:
                f.write(content)
            self.file_checksums[filename] = self.calculate_checksum(path)
            print(f"Created decoy: {path}")

    def check_integrity(self):
        """Checks the integrity of decoy files."""
        for filename, original_checksum in self.file_checksums.items():
            path = os.path.join(self.decoy_dir, filename)
            
            if not os.path.exists(path):
                self.log_tampering(f"File deleted: {filename}")
                continue
                
            current_checksum = self.calculate_checksum(path)
            if current_checksum != original_checksum:
                self.log_tampering(f"File modified: {filename}")
                # Update checksum to avoid repeated logging for same modification
                self.file_checksums[filename] = current_checksum
                
    def log_tampering(self, message):
        """Logs tampering attempts."""
        timestamp = datetime.now().isoformat()
        user = os.getlogin()
        log_entry = f"SECURITY ALERT: {message} | User: {user} | Time: {timestamp}"
        print(log_entry)
        logging.warning(log_entry)

    def start_monitoring(self, interval=5):
        """Starts a background monitoring loop."""
        self.running = True
        print(f"Starting Honey Pot Monitor on {self.decoy_dir}...")
        try:
            while self.running:
                self.check_integrity()
                time.sleep(interval)
        except KeyboardInterrupt:
            self.stop_monitoring()

    def stop_monitoring(self):
        self.running = False
        print("Stopping Honey Pot Monitor.")

if __name__ == "__main__":
    # Example usage:
    # We use a directory relative to the project for demonstration safety.
    # In a real scenario, this could be an absolute path outside the project.
    monitor = HoneyPotMonitor(decoy_dir="tests/decoy_safe_zone")
    monitor.create_decoys()
    monitor.start_monitoring()

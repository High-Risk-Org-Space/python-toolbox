import logging
import sys

# Mock GuiLogHandler
class GuiLogHandler(logging.Handler):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def emit(self, record):
        msg = self.format(record)
        self.callback(msg)

def log_to_box(msg):
    print(f"[GUI BOX] {msg}")

# Setup
root = logging.getLogger()
root.setLevel(logging.INFO)
root.addHandler(logging.StreamHandler(sys.stdout))

# GUI Frame Logger setup
logger = logging.getLogger("WPAutoGuard")
logger.setLevel(logging.INFO)
handler = GuiLogHandler(log_to_box)
logger.addHandler(handler)

# Child Logger usage
child = logging.getLogger("WPAutoGuard.Orchestrator")
child.info("Test message from Orchestrator")

print("Test complete.")

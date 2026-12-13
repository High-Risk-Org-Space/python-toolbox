"""
WP AutoGuard
WP AutoGuard: Automated WordPress updates with visual regression testing.
"""
import sys
import os

# Add project root to path if running directly
if __name__ == "__main__":
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
    from core.wp_autoguard.orchestrator import run_update_process
    # This script can be run directly, but primarily exists to be discovered by the GUI.
    print("Please use the GUI to run WP AutoGuard for now.")

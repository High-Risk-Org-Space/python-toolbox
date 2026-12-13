import os
import sys
import subprocess
import argparse

def run_tests():
    """Runs the pytest suite."""
    print("Running Automated Tests...")
    try:
        # Check if pytest is installed
        import pytest
    except ImportError:
        print("Error: pytest is not installed. Please run: pip install -r requirements-test.txt")
        return 1

    # Run pytest
    result = subprocess.call([sys.executable, "-m", "pytest"])
    return result

def run_honeypot_demo():
    """Runs the Honey Pot Security Monitor demo."""
    print("\n--- Honey Pot Security Monitor Demo ---")
    print("This will create decoy files in 'tests/security_sandbox' and monitor them.")
    print("Press Ctrl+C to stop.")
    
    from tests.security.honeypot_monitor import HoneyPotMonitor
    
    sandbox = os.path.join("tests", "security_sandbox")
    monitor = HoneyPotMonitor(sandbox)
    monitor.create_decoys()
    monitor.start_monitoring()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Python Toolbox Test Runner")
    parser.add_argument("--test", action="store_true", help="Run automated tests")
    parser.add_argument("--security", action="store_true", help="Run security monitor demo")
    parser.add_argument("--all", action="store_true", help="Run tests and then security monitor")
    
    args = parser.parse_args()
    
    if len(sys.argv) == 1:
        parser.print_help()
        sys.exit(0)

    if args.test or args.all:
        exit_code = run_tests()
        if exit_code != 0:
            sys.exit(exit_code)
            
    if args.security or args.all:
        run_honeypot_demo()

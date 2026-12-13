# Testing Architecture & Security Framework

This document outlines the automated testing framework and security monitoring system implemented for the Python Toolbox.

## 1. Directory Structure

```
tests/
├── unit/           # Unit tests for individual functions (mocked dependencies)
├── integration/    # Integration tests using temporary file systems
├── e2e/            # End-to-end workflow simulations
├── security/       # Security verification and Honey Pot implementation
├── fixtures/       # Test data and shared resources
├── conftest.py     # Pytest configuration and shared fixtures
└── __init__.py
```

## 2. Test Execution

### Prerequisites
Install test dependencies:
```bash
pip install -r requirements-test.txt
```

### Running Tests
You can run the full test suite using the provided runner script:
```bash
python run_tests.py --test
```
Or directly using pytest:
```bash
pytest
```

### Coverage Reports
The configuration is set to generate coverage reports automatically. 
Run `pytest` to see the coverage summary in the terminal.

## 3. Security Verification (Honey Pot)

The framework includes a **Honey Pot Security Monitor** designed to detect unauthorized access.

### How it works:
1. **Decoy Creation**: Generates "attractive" files (e.g., `passwords.txt`, `config.json`) in a designated directory.
2. **Integrity Monitoring**: A background process continuously calculates SHA-256 checksums of these files.
3. **Tamper Detection**: 
   - If a file is modified, the checksum changes, triggering an alert.
   - If a file is deleted, a deletion alert is triggered.
4. **Logging**: All security events are logged to `security_log.txt` with timestamps and the active user.

### Running the Monitor
To start the security monitor:
```bash
python run_tests.py --security
```
*Note: For safety, the default configuration places decoy files in `tests/security_sandbox` within the project. In a production environment, this path can be configured to a location outside the project root.*

## 4. Test Categories

- **Unit Tests**: Verify logic in isolation (e.g., `test_file_operations.py`). Use mocks for filesystem operations to be fast and safe.
- **Integration Tests**: Verify interaction with the filesystem using temporary directories (e.g., `test_file_workflows.py`).
- **E2E Tests**: Simulate complete user scenarios (e.g., `test_full_workflow.py`).

## 5. Failure Analysis

- **Logs**: Check `security_log.txt` for security monitor failures.
- **Pytest Output**: Detailed tracebacks are provided for failed assertions. Use `pytest -vv` for more verbosity.

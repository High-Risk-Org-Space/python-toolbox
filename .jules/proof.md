## 2024-07-15 - Testing File System Operations with a Temporary Directory
**Scenario:** The `FileNamingManager` class in `core/filesystem.py`, which renames files on disk, had no test coverage.
**Learning:** Testing file system operations can be done safely and reliably by creating a temporary directory in `setUp` and removing it in `tearDown`. This isolates the test from the rest of the file system and prevents side effects.
**Action:** For future tests involving file I/O, use a temporary directory structure to ensure tests are self-contained and idempotent.

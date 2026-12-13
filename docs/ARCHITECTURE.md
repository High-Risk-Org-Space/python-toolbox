# Architecture

This document provides a high-level overview of the Python Toolbox's architecture, key design patterns, and project structure.

## 🏛️ Key Architectural Concepts

### Layered Design
```
GUI Layer (utils/gui.py, utils/navigator.py) → User interface
    ↓
Utility Wrappers (utils/*.py)                 → Connects GUI actions to core logic
    ↓
Core Layer (core/*.py)                        → Business logic (filesystem, media, workflow, automation)
    ↓
Design Patterns (core/patterns.py)            → Reusable architectural foundation
    ↓
Foundation (utils/path_utils.py, utils/scope_validator.py) → Low-level utilities
```

### Centralized Processing
- **FileSystemManager** - All file operations (copy, move, rename, remove, hash)
- **FileCopyManager** - Manages file copy operations using a pluggable, declarative batch strategy.
- **FileNamingManager** - Naming operations (hash prefix, conflict resolution, restoration).
- **ConflictResolutionStrategy** - Pluggable logic for handling filename clashes (Number suffix, Timestamp, Fail).
- **MediaProcessor** - All media operations (convert, trim, batch)
- **WebBatchProcessor** - Framework for browser-based automation tasks.
- **PollingMonitor** - Architectural framework for periodic status monitoring.
- **WorkflowEngine** - Executes multi-step processing pipelines.
- **BatchProcessor** - Generalized engine for batch file operations.
- **BatchPipeline** - Composite strategy for chaining multiple batch operations.
- **PatternContext** - Pattern matching and replacement strategies (regex, simple).
- **ExtractionStrategy** - General framework for data extraction (regex, line-based).
- **SetAnalysisStrategy** - Performs cross-file set operations (union, intersection, unique).
- **OrganizeByPatternStrategy** - Declarative file reorganization into hierarchical structures.
- **DataProcessingPipeline** - Modular engine for in-memory data transformations (e.g., Image Processing).
- **SizeFilter** - Size parsing and filtering

### Architectural Patterns
The project leverages several key design patterns to ensure modularity and reduce code duplication:
- **Strategy Pattern**: Used extensively for media conversion, file copying, monitoring, and pattern matching, allowing algorithms to be swapped at runtime.
- **Template Method Pattern**: Employed in the batch processing framework to define the skeleton of an operation while letting strategies implement specific steps.
- **Data Processing Pipeline**: Used for complex, multi-step transformations (e.g., image processing) where data flows through a sequence of processors.

### Tool Discovery Mechanism
A unique feature of the Python Toolbox is its dynamic tool discovery. The `get_functions` utility in `utils/gui.py` scans specific project directories (`file_manipulation/`, `standalone/`, `utils/`, `automation/`) to find available tools.
- **Dynamic Descriptions**: It extracts module-level docstrings from the Python files in these entry-point directories to provide real-time descriptions in the GUI status bar. **Note**: It does not scan the `core/` directory; docstrings for discovery must be in the wrapper or script file.
- **Self-Documenting GUI**: This ensures that as new tools are added via entry-point scripts, they are automatically documented within the application interface.

### Security Features
- Scope validation prevents operations outside allowed directories
- Path normalization handles edge cases
- Consistent error handling across all operations

## 📁 Project Structure

The repository is organized into the following directories:

```
python_toolbox/
├── core/                 # Core application logic, decoupled from the UI.
│   ├── automation.py     # Generalized Web Automation Framework using Playwright.
│   ├── filesystem.py     # Handles all file I/O operations (copy, move, hash).
│   ├── media.py          # Media processing logic (video, audio, image conversion).
│   ├── monitoring.py     # Architectural framework for resource and status monitoring.
│   ├── patterns.py       # Implements reusable design patterns (Strategy, BatchProcessor).
│   └── workflow.py       # Manages multi-step, automated workflows.
│
├── utils/                # GUI components and utility scripts that connect the UI to core logic.
│   ├── gui.py            # Main application window, frames, and widgets.
│   ├── navigator.py      # Entry point for the main menu navigator.
│   ├── path_utils.py     # Low-level file system and path manipulation utilities.
│   ├── scope_validator.py # Security utility for validating file operation boundaries.
│   └── ...               # Other UI-related helpers and wrappers.
│
├── file_manipulation/    # Standalone scripts focused on file and directory tasks.
│   └── hash_manipulation.py # Example: script for adding/removing hash prefixes.
│
├── automation/           # Web automation scripts, partially integrated into the GUI.
│
├── standalone/           # Legacy or miscellaneous scripts, with key utilities integrated into the GUI.
│
├── tests/                # Unit, integration, and end-to-end tests.
│
├── docs/                 # Project documentation, including this file.
│
├── .github/              # GitHub-specific files (e.g., issue templates, workflows).
│
├── main.py               # Main entry point to launch the GUI application.
├── run.bat               # Automated setup and launch script for Windows.
├── run.sh                # Automated setup and launch script for macOS/Linux.
├── requirements.txt      # Core application dependencies.
├── requirements-test.txt # Dependencies required for running tests.
└── automation/
    └── requirements.txt  # Browser automation-specific dependencies.
```

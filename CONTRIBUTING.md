# Contributing to Python Toolbox

Thank you for your interest in contributing to the Python Toolbox! This guide will help you set up your development environment and understand the process for adding new features and tools.

## 🛠️ Development Setup

### 1. Prerequisites
- **Python 3.8+**
- **FFmpeg** (for media operations)
- **Git**

### 2. Manual Setup
We recommend using a virtual environment to manage dependencies.

1.  **Clone the repository**:
    ```bash
    git clone https://github.com/your-username/python-toolbox.git
    cd python-toolbox
    ```

2.  **Create and Activate a Virtual Environment**:
    - **Windows**:
      ```bash
      python -m venv venv
      venv\Scripts\activate
      ```
    - **macOS/Linux**:
      ```bash
      python3 -m venv venv
      source venv/bin/activate
      ```

3.  **Install Dependencies**:
    ```bash
    pip install -r requirements.txt -r requirements-test.txt -r automation/requirements.txt
    ```

4.  **Install Playwright Browsers** (for automation tools):
    ```bash
    playwright install
    ```

## 🧪 Testing

The project uses `pytest` for testing. You can run the full suite using the runner script:

```bash
python run_tests.py --test
```

Or directly via pytest:

```bash
pytest
```

For more details on the testing architecture, see **[docs/TESTING.md](docs/TESTING.md)**.

## 🏗️ How to Add a New Tool

The Python Toolbox is designed to be easily extensible. Follow these steps to add a new tool to the GUI:

### 1. Implement Core Logic
Add your business logic to a new or existing file in the `core/` directory. Ensure your code is decoupled from the UI.

### 2. Add a Module-Level Docstring
The GUI uses dynamic discovery to generate menu descriptions by scanning wrapper and entry-point directories (`utils/`, `standalone/`, `file_manipulation/`, `automation/`).

Add a clear, single-line docstring at the top of your **entry-point script** (the file located in one of the scanned directories, NOT the core logic file in `core/`):
```python
"""Converts text to speech using a local engine."""
import ...
```

### 3. Create a GUI Frame
In `utils/gui.py` (or a separate file in `utils/`), create a new frame class that inherits from `BaseFrame`. This class should handle user input and call your core logic.

```python
class MyNewToolFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)
        # Add widgets (labels, entries, buttons) here
```

### 4. Register the Tool
In `utils/gui.py`, update the `App` class:
1.  **Add to `self.frames`**: Link your tool's name to the frame class.
2.  **Add to `self.categories`**: Place your tool name in the appropriate menu category.

```python
self.frames = {
    ...
    "my_new_tool": MyNewToolFrame,
}

self.categories = {
    ...
    "Text Tools": ["permutation", "string_to_sum", "my_new_tool"],
}
```

## 📜 Coding Conventions

We follow specific resilience and observability patterns. Look for these markers in the codebase:

- **⚛️ Catalyst**: Used for architectural generalizations and design patterns (Strategy, Template Method).
- **🛡️ Aegis**: Used for stability and hardening (thread safety, input validation, error handling).
- **📡 Trace**: Used for high-value telemetry and logging.

### General Guidelines
- **Thread Safety**: Always use `self.run_in_thread()` for long-running operations in the GUI to keep the UI responsive.
- **Path Security**: Use `utils/scope_validator.py` to ensure file operations stay within allowed boundaries.
- **Centralized Logic**: Always use `core/filesystem.py` for file I/O and `core/media.py` for media processing.

## 🎁 Submitting Changes
1.  Create a descriptive branch name.
2.  Ensure all tests pass.
3.  Include documentation updates if applicable.
4.  Submit a Pull Request for review.

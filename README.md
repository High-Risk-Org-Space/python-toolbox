# Python Toolbox

A full-featured GUI application for media conversion, file operations, and directory management with centralized processing and intelligent automation.

## ✨ Key Features

### 🖥️ Modern GUI Interface
- **Two-level tabbed navigation** - Organized by category (`File Management`, `Text Tools`, `Media Tools`, `Workflow`, `Security`, `Automation`) with tool sub-tabs
- **Quick Tool Switcher (`Ctrl+K`)** - Instant search across all tools by name, category, or description
- **Theme & State Persistence** - Persistent `System` / `Light` / `Dark` theme toggle and per-tool config saving in `.toolbox_state.json` with one-click **Reset Tool**
- **Threaded operations** - Non-blocking UI with shared progress bar and cooperative **Cancel** support for long-running tasks

### 🏗️ Centralized Architecture
- **Single source of truth** - All file operations go through `core/filesystem.py`
- **Unified media processing** - All conversions and trimming in `core/media.py`
- **Consistent validation** - Scope checking prevents accidental operations outside project boundaries
- **No code duplication** - 85% reduction in redundant code across utilities

### 📦 Powerful Utilities

**Workflow**
- **Multi-step Automation** - Chain multiple file and media operations together
- **Save & Load** - Create reusable workflow configurations in JSON format
- **Progress Tracking** - Real-time feedback for each step in the pipeline

**Media Tools**
- **Media Converter** - Convert video, audio, and images (MKV, MP4, MP3, WAV, WebP, etc.)
- **Media Trimmer** - Trim media by time range with fast stream copying
- **Image Processor** - Automated scaling, center-cropping, and optimization
- **Metadata Stripper** - Inspect and strip EXIF/GPS/tag metadata from images, audio, and video
- **Subtitle & Audio Extractor** - Convert LRC subtitles to VTT/SRT, extract audio from video, or mux subtitles

**File Management**
- **File Unlocker** - Batch unlock/decrypt PDF, Office (`.docx`/`.xlsx`/`.pptx`/`.doc`/`.xls`/`.ppt`), `.zip`, `.7z`, `.rar`, `.p12`/`.pfx`, and `.pem`/`.key` files with extract-on-decrypt, check-only, and bounded phrase-fragment builder
- **Duplicate Finder** - Scan by size + partial hash + SHA-256 with dry-run preview, quarantine, or delete
- **Archive Creator** - Create standard or password-protected ZIP (AES-256) and 7z archives
- **Checksum Verifier** - Compute MD5/SHA-1/SHA-256/SHA-512 digests and verify against expected hashes or files
- **File Copier** - Flatten, preserve, or filter directory structures
- **Directory Flattener** - Categorize and move files to root with conflict prevention
- **File Operations** - Pattern-based renaming, removal, and checksum verification
- **Hash Manipulation** - Add random hash prefixes or restore original names

**Security**
- **Security Scanner** - Scan for API keys, passwords, and secrets
- **API Key Generator** - Create strong URL-safe keys with an optional prefix and copy them to the clipboard
- **Key Pair Generator** - Create Ed25519 (default), ECDSA P-256/P-384, or RSA key pairs in OpenSSH or PKCS#8 PEM format with optional passphrase; copy or save with `0600` permissions
- **Pattern-based detection** - Recursive scanning with customizable patterns

**Automation**
- **Chrome Spreadsheet Autofilling** - Bulk redirect management via browser automation
- **Site Crawler** - Full-site archival crawler with Chrome, multi-viewport screenshots, console error logging, soft-404 detection, and `.tar.xz` crawl versioning
- **Sitemap Image Downloader** - Fetch sitemaps, select pages interactively, download images, and run Pillow + optional OpenCV image-quality analysis
- **CSV Integration** - Drive web tasks from structured spreadsheet data

**Text Tools**
- **Format Converter & Regex Tester** - Convert JSON ↔ YAML ↔ CSV, Base64/URL encode/decode, and preview regex replacements
- **YAML Combiner** - Consolidate multiple YAML files into a single document
- **Permutation Generator** - Generate random variations of input strings with optional input-string scrambling
- **String Number Extractor** - Extract and sum numerical values from unstructured text

## 📁 Project Structure

For a detailed file-by-file breakdown of the project structure and key architectural patterns, please see the **[Architecture Document](docs/ARCHITECTURE.md)**.

## 💻 Technology Stack

- **Core Framework**: Python 3, chosen for its extensive standard library and robust support for cross-platform development.
- **GUI**: `tkinter` and `customtkinter`, selected for their lightweight nature and intuitive API. While `tkinter` is built-in, `customtkinter` provides a modern, themed look and feel.
- **Media Processing**: `ffmpeg`, used as the powerful, industry-standard backend for all video and audio manipulation.
- **Image Manipulation**: `Pillow`, leveraged for its comprehensive and easy-to-use API for image processing tasks.
- **Automation**: `Playwright`, used for browser control in the automation scripts.
- **Testing**: `pytest`, chosen for its powerful fixture model and clear, scalable test organization.

## 🛠️ Setup

This guide provides a unified set of instructions to get the Python Toolbox up and running for both users and developers.

### 1. Prerequisites
- **Python 3.8+**: Ensure Python is installed and accessible from your terminal.
- **FFmpeg**: Required for all media operations. Make sure it is installed and available in your system's PATH.
- **OptiPNG** (Optional): Recommended for enhanced PNG image optimization.

### 2. Automated Setup (Recommended)
This is the easiest way to get started. The repository includes automated scripts that handle everything for you, including creating a virtual environment, installing dependencies, and launching the app.

- **On Windows**:
  ```bash
  run.bat
  ```
  `run.bat` first fast-forwards the current branch from its upstream. Use `run.bat --no-update` to skip this.
- **On macOS/Linux**:
  ```bash
  chmod +x run.sh
  ./run.sh
  ```
  `run.sh` also fast-forwards the current branch first. Use `./run.sh --no-update` to skip this.

### 3. Manual Setup (For Contributors)
If you prefer to set up your environment manually or plan to contribute to the project, follow these steps.

1.  **Create and Activate a Virtual Environment**:
    ```bash
    python3 -m venv venv
    source venv/bin/activate  # On Windows, use `venv\Scripts\activate`
    ```

2.  **Install All Dependencies**:
    This single command installs all packages required for the core application, testing, and automation scripts.
    ```bash
    pip install -r requirements.txt -r requirements-test.txt -r automation/requirements.txt
    ```

3.  **Install Playwright Browsers** (Optional):
    If you intend to run the automation scripts, you must also install the necessary browser drivers.
    ```bash
    playwright install
    ```

4.  **Verify Your Setup**:
    After installation, you can run the test suite to ensure everything is working correctly.
    ```bash
    python run_tests.py --test
    ```

## 🤖 Automation and Standalone Scripts

While the primary way to use the Python Toolbox is through the GUI, this repository also includes powerful automation and standalone scripts. **Key utilities from these directories are fully integrated into the GUI**, but can also be run independently for specialized tasks.

### Automation Scripts (`automation/`)
Includes tools for browser-based automation. The **Chrome Spreadsheet Autofilling** tool is fully integrated into the GUI under the **Automation** menu. See **[automation/README.md](automation/README.md)** for details.

### Miscellaneous Scripts (`standalone/`)
Includes legacy and utility scripts. High-value tools like the **Image Processor**, **Permutation Generator**, and **String Number Extractor** are integrated into the GUI. See **[standalone/README.md](standalone/README.md)** for details.


## 🎯 Usage Examples

### GUI Mode (Recommended)
```bash
uv run main.py
# or: python main.py
```
Use the category and tool tabs, or press `Ctrl+K` to search and jump to any tool.

### Common Workflows

**Batch convert videos:**
1. Launch GUI → Media Tools → Media Converter
2. Select directory and conversion type
3. Choose output format and options
4. Click Convert

**Flatten nested directories:**
1. Launch GUI → File Management → Directory Flattener
2. Select directory to flatten
3. Choose categorization and prefix options
4. Click Flatten

**Scan for security issues:**
1. Launch GUI → Security → Security Scanner
2. Click Scan Directory
3. Review findings in results panel

## 🔄 Version History

**v3.0 - Architecture Consolidation** (Current)
- Full-featured GUI with menu navigation and tooltips
- Centralized `core/` module for all operations
- 85% code duplication eliminated
- Unified error handling and validation
- Scope validation for security
- Threaded operations for responsive UI

**v2.0 - Consolidation Update**
- Consolidated 17 standalone scripts into unified utilities
- Improved UI consistency
- Added batch processing

**v1.0 - Initial Release**
- Standalone command-line scripts


## 🤝 Contributing

Contributions are welcome! Whether you're fixing a bug, adding a new tool, or improving documentation, we value your help.

Please see our **[Contribution Guide](CONTRIBUTING.md)** for detailed instructions on:
- Setting up your development environment.
- How to add a new tool to the GUI.
- Running the automated test suite.
- Project-specific coding standards (Catalyst, Aegis, Trace).

## 📝 License

MIT License - See LICENSE file for details

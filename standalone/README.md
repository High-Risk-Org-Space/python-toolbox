# Standalone Scripts

This directory contains a variety of legacy, utility, and miscellaneous scripts. While originally designed as independent tools, several key utilities have been integrated into the main Python Toolbox GUI for better accessibility.

## 🚀 Integrated Utilities

These scripts are fully integrated into the main application and can be accessed via the GUI. They remain here as standalone clients of the core logic.

- **Image Processor** (`image_processor.py`): Scalable, center-cropped, and optimized image processing. Found in **Media Tools**.
- **Permutation Generator** (`permutation.py`): Generates random variations of input strings. Found in **Text Tools**.
- **String Number Extractor** (`string_to_sum.py`): Extracts and sums numerical values from raw text. Found in **Text Tools**.
- **YAML Combiner** (`combine_yml_files.py`): Consolidates multiple YAML files into a single document. Found in **Text Tools**.

## 🛠️ Standalone & Legacy Utilities

The following scripts are maintained as standalone tools for specific tasks or as demonstrations of core patterns.

- **RMB Translate** (`RMB_Translate.py`): Translates numbers into their Chinese RMB representation (e.g., for financial documents).
- **File Transfer** (`File_transfer.py`): A command-line interface for various file and directory operations using the batch processing framework.
- **Reminder & Notifications** (`reminder.py` / `Test.py`): Displays a sequence of reminders as Windows 10 notifications at configurable intervals.
- **Compare & Extract** (`compare.py`): Extracts and normalizes URLs from file content for comparison or verification.
- **Network Monitor** (`record-disconnection.py`): A utility to monitor and record network disconnections over time.
- **Batch Pipeline Demo** (`1.py`): Demonstrates the use of `BatchPipeline` to chain multiple file operations (deletion and flattening).
- **Specialized Organizer** (`revert moving from working 2 to working 3.py`): A script for organizing files into a two-level folder structure based on year and month.

## 📖 Standalone Usage: Image Processor

The Image Processor is one of the most powerful standalone tools. It automates image scaling, cropping, and optimization.

**Features:**
- Scales images so the shorter edge is 512 pixels.
- Crops the center to create a 512x512 square.
- Converts to PNG with lossless compression.
- Supports `optipng` optimization if available.

**Usage:**
1. **Create Directories**: Create `input` and `output` folders in this directory.
2. **Add Images**: Place source images in the `input` directory.
3. **Run the Script**:
   ```bash
   python image_processor.py
   ```
4. **Results**: Processed images are saved in `output`, preserving the original folder structure.

## ⚙️ Running Other Standalone Scripts

Most standalone scripts can be run directly from the terminal. Ensure you have activated your virtual environment and installed the project dependencies as described in the root **[README.md](../README.md)**.

```bash
python <script_name>.py
```

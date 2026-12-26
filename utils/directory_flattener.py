"""Directory flattening operations using centralized core modules.

This module provides functionality to flatten nested directory structures by
moving all files to the top level with optional categorization and prefixing.
"""
import os
from tkinter import messagebox
from utils.path_utils import normalize_path
from core.filesystem import FileSystemManager
from core.patterns import run_batch_operation, FlatteningBatchStrategy

def flatten_directory(directory: str, categorize: bool = False, prefix_style: str = 'full'):
    """Flatten directory by moving all files from subdirectories to top level.

    This function is now a declarative client of the batch processing framework.
    It defines the "what" (flattening with certain options) and delegates the
    "how" (file iteration, filtering, and the move operation) to the reusable
    `FlatteningBatchStrategy`.

    Args:
        directory: Directory to flatten.
        categorize: If True, organize files into media type subdirectories.
        prefix_style: Prefix style for filenames ('full', 'short', 'none').
    """
    directory = normalize_path(directory)
    if not directory or not os.path.isdir(directory):
        messagebox.showerror("Error", "Invalid directory path.")
        return

    # ⚛️ Catalyst: The imperative os.walk loop has been replaced by a
    # declarative call to the batch processing framework. The complex logic
    # is now encapsulated within the reusable FlatteningBatchStrategy.
    strategy = FlatteningBatchStrategy(
        directory=directory,
        categorize=categorize,
        prefix_style=prefix_style
    )
    run_batch_operation(directory, strategy, recursive=True)

    # Clean up empty directories after moving all files.
    # This is done after the batch operation is complete.
    FileSystemManager.remove_empty_dirs(directory)

    # Provide user feedback.
    messagebox.showinfo("Success", "Directory flattened.")

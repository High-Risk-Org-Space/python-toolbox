"""Hash-based file naming operations using centralized core modules.

This module provides functionality to add random hash prefixes to filenames
for obfuscation and restore original names using a mapping file.
"""
from tkinter import messagebox
from core.filesystem import FileNamingManager

def add_random_hash(directory):
    """Add random hash prefix to all files in directory.
    
    Renames all files to format: {hash}_{original_name}
    Creates file_map.json to store original names for restoration.
    
    Args:
        directory: Directory containing files to rename
    """
    try:
        # Delegate to core module for hash prefix operation
        FileNamingManager.add_hash_prefix(directory)
        # Provide user feedback
        messagebox.showinfo("Success", "Hashes added and map file created.")
    except Exception as e:
        # Show error to user
        messagebox.showerror("Error", str(e))

def restore_file_names(directory, map_file_path):
    """Restore original filenames using a mapping file.
    
    Args:
        directory: Directory containing files to restore
        map_file_path: Path to JSON file containing filename mappings
    """
    try:
        # Delegate to core module for restoration
        FileNamingManager.restore_from_map(directory, map_file_path)
        # Provide user feedback
        messagebox.showinfo("Success", "Filenames restored.")
    except Exception as e:
        # Show error to user
        messagebox.showerror("Error", str(e))

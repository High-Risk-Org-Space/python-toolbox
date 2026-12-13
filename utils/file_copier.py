"""File copying operations using centralized core modules.

This module provides user-facing functions for copying files with different
strategies and filters. All operations delegate to core modules.
"""
from tkinter import messagebox
from core.filesystem import FileCopyManager
from core.patterns import SizeFilter


def copy_files_flatten(source_dir, dest_dir):
    """Copy all files from source (including subdirectories) to a single destination directory."""
    FileCopyManager.copy(source_dir, dest_dir, strategy='flatten')
    messagebox.showinfo("Success", "Files copied and flattened.")


def copy_files_preserve_structure(source_dir, dest_dir):
    """Copy files from source to destination, preserving directory structure."""
    FileCopyManager.copy(source_dir, dest_dir, strategy='preserve')
    messagebox.showinfo("Success", "Files copied with structure preserved.")


def copy_structure_only(source_dir, dest_dir):
    """Copy only the directory structure (no files) from source to destination."""
    FileCopyManager.copy_structure(source_dir, dest_dir)
    messagebox.showinfo("Success", "Directory structure copied.")


def copy_files_by_filter(source_dir, dest_dir, min_size=None, max_size=None, extensions=None, include_subfolders=True):
    """Copy files matching size and extension filters, preserving structure."""
    min_b = SizeFilter.parse_size(min_size) if min_size else 0
    max_b = SizeFilter.parse_size(max_size) if max_size else float('inf')
    ext_list = [e.strip() for e in extensions.split(',')] if extensions else None

    FileCopyManager.copy(
        source_dir,
        dest_dir,
        strategy='filtered',
        min_size=min_b,
        max_size=max_b,
        extensions=ext_list,
        recursive=include_subfolders
    )
    messagebox.showinfo("Success", "Files copied based on filter.")


# Legacy compatibility function
def parse_size(size_str):
    """Parse human-readable size string to bytes (legacy compatibility).
    
    Args:
        size_str: Size string (e.g., "10MB")
    
    Returns:
        Size in bytes
    """
    return SizeFilter.parse_size(size_str)

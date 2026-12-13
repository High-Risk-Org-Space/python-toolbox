"""Media trimming operations using centralized core modules.

This module provides user-facing functions for media trimming with GUI feedback.
All operations delegate to core.media module.
"""
from tkinter import messagebox
from core.media import MediaProcessor

def trim_media(file_path, output_path, start_time, end_time, remove_metadata=False):
    """Trim media file to specified time range.
    
    Args:
        file_path: Path to input media file
        output_path: Path to output file
        start_time: Start time in seconds
        end_time: End time in seconds
        remove_metadata: If True, remove metadata from output
    """
    try:
        # Delegate to core module for trimming
        MediaProcessor.trim_media(file_path, output_path, start_time, end_time, remove_metadata)
        # Provide user feedback
        messagebox.showinfo("Success", f"Trimmed file saved to {output_path}")
    except Exception as e:
        # Show error to user
        messagebox.showerror("Error", f"Failed to trim {file_path}: {e}")

def batch_trim(directory, start_time, end_time, remove_metadata=False, include_subfolders=False):
    """Batch trim media files in a directory.
    
    Args:
        directory: Directory containing files to trim
        start_time: Start time in seconds
        end_time: End time in seconds
        remove_metadata: If True, remove metadata from output
        include_subfolders: If True, include subdirectories
    """
    try:
        # Delegate to core module for batch trimming
        processed = MediaProcessor.batch_trim(directory, start_time, end_time, remove_metadata, include_subfolders)
        # Provide user feedback
        messagebox.showinfo("Success", f"Batch trimming completed. {len(processed)} files processed.")
    except Exception as e:
        # Show error to user
        messagebox.showerror("Error", str(e))

if __name__ == "__main__":
    pass

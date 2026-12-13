"""Media conversion operations using centralized core modules.

This module provides user-facing functions for media conversion with GUI feedback.
All operations delegate to core.media module.
"""
from tkinter import messagebox
from core.media import MediaProcessor

def convert_lrc_to_vtt(lrc_path):
    """Convert LRC subtitle file to VTT format.
    
    Args:
        lrc_path: Path to LRC file
    
    Returns:
        Path to output VTT file
    """
    # Delegate to core module
    return MediaProcessor.convert_lrc_to_vtt(lrc_path)

def batch_convert(directory, conversion_type, include_subfolders=False, **kwargs):
    """Batch convert media files in a directory.
    
    Args:
        directory: Directory containing files to convert
        conversion_type: Type of conversion ('video', 'audio', 'image', 'lrc_to_vtt')
        include_subfolders: If True, include subdirectories
        **kwargs: Additional options (output_format, quality, remove_original, etc.)
    """
    try:
        # Delegate to core module for batch conversion
        processed = MediaProcessor.batch_convert(directory, conversion_type, include_subfolders, **kwargs)
        # Provide user feedback
        messagebox.showinfo("Success", f"Batch conversion complete. {len(processed)} files processed.")
    except Exception as e:
        # Show error to user
        messagebox.showerror("Error", str(e))

if __name__ == "__main__":
    pass

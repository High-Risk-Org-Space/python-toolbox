"""File operations using centralized core modules.

This module provides user-facing functions for file operations with GUI feedback.
All operations delegate to core modules for consistency.
"""
from tkinter import messagebox
from core.filesystem import FileSystemManager
from core.patterns import (
    run_batch_operation,
    RenameBatchStrategy,
    RemoveBatchStrategy,
    RegexMatchingStrategy,
    SimpleMatchingStrategy,
    SizeFilter,
)

def rename_pattern(directory, pattern, replacement, use_regex=False, recursive=False):
    """Rename files in directory based on pattern matching.
    
    Args:
        directory: Directory containing files to rename
        pattern: Pattern to search for in filenames
        replacement: Text to replace pattern with
        use_regex: If True, use regex; if False, simple string replace
        recursive: If True, include subdirectories
    """
    # ⚛️ Catalyst: Refactored to use the declarative batch processing framework.
    # This aligns the operation with the modern architectural pattern of using
    # strategies, improving consistency and maintainability.
    matching_strategy = RegexMatchingStrategy() if use_regex else SimpleMatchingStrategy()
    strategy = RenameBatchStrategy(
        pattern,
        replacement,
        strategy=matching_strategy,
        directory=directory
    )
    results = run_batch_operation(directory, strategy, recursive=recursive)
    messagebox.showinfo("Success", f"{len(results)} files renamed.")

def remove_files_by_pattern(directory, pattern, use_regex=False, recursive=False):
    """Remove files in directory where filename matches pattern.
    
    Args:
        directory: Directory containing files to remove
        pattern: Pattern to search for in filenames
        use_regex: If True, use regex; if False, simple substring match
        recursive: If True, include subdirectories
    """
    # ⚛️ Catalyst: Refactored to use the declarative batch processing framework.
    matching_strategy = RegexMatchingStrategy() if use_regex else SimpleMatchingStrategy()
    strategy = RemoveBatchStrategy(
        pattern,
        strategy=matching_strategy,
        directory=directory
    )
    results = run_batch_operation(directory, strategy, recursive=recursive)
    messagebox.showinfo("Success", f"{len(results)} files removed.")

def calculate_checksum(file_path, algorithm='sha256'):
    """Calculate hash checksum of a file.
    
    Args:
        file_path: Path to file
        algorithm: Hash algorithm (sha256, md5, sha1, etc.)
    
    Returns:
        Hexadecimal hash string
    """
    # Delegate to core module
    return FileSystemManager.calculate_hash(file_path, algorithm)

def verify_checksum(file_path, expected_checksum, algorithm='sha256'):
    """Verify file checksum matches expected value.
    
    Args:
        file_path: Path to file
        expected_checksum: Expected hash value
        algorithm: Hash algorithm (sha256, md5, sha1, etc.)
    
    Returns:
        True if checksums match, False otherwise
    """
    # Calculate checksum and compare
    return calculate_checksum(file_path, algorithm) == expected_checksum

def batch_checksum(directory, algorithm='sha256', recursive=False):
    """Calculate checksums for all files in directory and save to file.
    
    Args:
        directory: Directory containing files
        algorithm: Hash algorithm (sha256, md5, sha1, etc.)
        recursive: If True, include subdirectories
    """
    from utils.path_utils import normalize_path
    from core.patterns import run_batch_operation, ChecksumBatchStrategy
    import os
    
    d = normalize_path(directory)
    
    # ⚛️ Catalyst: The imperative file iteration has been replaced by a
    # declarative call to the batch processing framework. The checksum
    # calculation logic is now encapsulated in the reusable ChecksumBatchStrategy.
    strategy = ChecksumBatchStrategy(directory=d, algorithm=algorithm)
    results = run_batch_operation(d, strategy, recursive=recursive)
    
    # Save checksums to text file
    out_path = os.path.join(d, 'checksums.txt')
    with open(out_path, 'w') as f:
        for line in results:
            f.write(f'{line}\n')
    
    # Provide user feedback
    messagebox.showinfo("Success", "Checksums calculated and saved to checksums.txt.")

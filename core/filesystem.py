"""Centralized file system operations with validation and error handling.

This module provides a single source of truth for all file system operations,
ensuring consistent validation, error handling, and security across the entire
application. All file operations should go through these classes.
"""
import os
import shutil
import hashlib
import json
import logging
from pathlib import Path
from typing import Optional, Callable, List, Tuple
from abc import ABC, abstractmethod
from utils.path_utils import normalize_path, iter_files
from utils.scope_validator import validate_operation

class FileSystemManager:
    """Centralized manager for all file system operations.
    
    This class provides static methods for common file operations with built-in
    validation and security checks. All operations normalize paths and optionally
    validate that operations stay within an allowed scope.
    """
    
    @staticmethod
    def _check_write_permission(directory: str) -> None:
        """Check if the directory is writable.

        Args:
            directory: The directory to check.

        Raises:
            PermissionError: If the directory is not writable.
        """
        # 🛡️ Aegis: Check for write permissions before attempting a file operation.
        # This prevents a crash from a PermissionError and provides a clearer
        # error message to the user.
        if not os.access(directory, os.W_OK):
            raise PermissionError(f"Destination directory is not writable: {directory}")

    @staticmethod
    def copy_file(src: str, dst: str, scope: Optional[str] = None, on_conflict: str = 'number_suffix') -> None:
        """Copy a file from source to destination with optional scope validation.
        
        Args:
            src: Source file path
            dst: Destination file path (can be file or directory)
            scope: Optional directory scope to validate operations stay within
            on_conflict: Strategy for handling filename conflicts.
        
        Raises:
            ValueError: If scope validation fails or strategy is unknown.
            OSError: If file operation fails.
            FileExistsError: If 'fail' strategy is used and file exists.
        """
        # Normalize paths to handle quotes, env vars, and resolve relative paths
        src = normalize_path(src)
        dst = normalize_path(dst)
        
        # Validate operations stay within allowed scope (security)
        if scope:
            validate_operation(src, scope, "copy source")
            validate_operation(dst, scope, "copy destination")

        # ⚛️ Catalyst: Correctly handle directory destinations.
        # If dst is a directory, conflict resolution must apply to the filename
        # inside that directory, not the directory name itself.
        if os.path.isdir(dst):
            target_path = os.path.join(dst, os.path.basename(src))
        else:
            target_path = dst
        
        final_dst = FileNamingManager.resolve_conflict(target_path, on_conflict)

        # Ensure the final destination directory exists before copying
        os.makedirs(os.path.dirname(final_dst), exist_ok=True)
        FileSystemManager._check_write_permission(os.path.dirname(final_dst))

        # Use copy2 to preserve metadata (timestamps, permissions)
        try:
            shutil.copy2(src, final_dst)
        except OSError as e:
            logging.error("Failed to copy file from %s to %s: %s", src, final_dst, e)
            raise
    
    @staticmethod
    def move_file(src: str, dst: str, scope: Optional[str] = None, on_conflict: str = 'number_suffix') -> None:
        """Move a file from source to destination with optional scope validation.
        
        Args:
            src: Source file path
            dst: Destination file path
            scope: Optional directory scope to validate operations stay within
            on_conflict: Strategy for handling filename conflicts.
        """
        src = normalize_path(src)
        dst = normalize_path(dst)
        
        # Validate both source and destination are within scope
        if scope:
            validate_operation(src, scope, "move source")
            validate_operation(dst, scope, "move destination")

        # 🐞 Glitch: Add directory destination handling, mirroring copy_file.
        # If dst is a directory, the actual destination path for the file
        # should be inside that directory. Conflict resolution must apply
        # to the filename, not the directory name.
        if os.path.isdir(dst):
            target_path = os.path.join(dst, os.path.basename(src))
        else:
            target_path = dst
        
        final_dst = FileNamingManager.resolve_conflict(target_path, on_conflict)

        # Ensure the final destination directory exists before moving
        os.makedirs(os.path.dirname(final_dst), exist_ok=True)
        FileSystemManager._check_write_permission(os.path.dirname(final_dst))

        try:
            shutil.move(src, final_dst)
        except OSError as e:
            logging.error("Failed to move file from %s to %s: %s", src, final_dst, e)
            raise
    
    @staticmethod
    def remove_file(path: str, scope: Optional[str] = None) -> None:
        """Remove a file with optional scope validation.
        
        Args:
            path: File path to remove
            scope: Optional directory scope to validate operation stays within

        Raises:
            OSError: If remove operation fails.
        """
        path = normalize_path(path)
        
        # Validate file is within scope before deletion (security)
        if scope:
            validate_operation(path, scope, "remove")

        # 🛡️ Aegis: Use atomic try/except to prevent TOCTOU race condition.
        # We re-raise the exception after logging (except for FileNotFoundError)
        # to ensure that critical failures (like PermissionError) are correctly
        # identified by the calling context.
        try:
            os.remove(path)
        except FileNotFoundError:
            # Silently ignore if the file is already gone, as the desired
            # state (file removed) is achieved.
            pass
        except OSError as e:
            logging.error("Failed to remove file %s: %s", path, e)
            raise
    
    @staticmethod
    def rename_file(old: str, new: str, scope: Optional[str] = None, on_conflict: str = 'number_suffix') -> None:
        """Rename a file with optional scope validation and conflict resolution.
        
        Args:
            old: Current file path
            new: New file path
            scope: Optional directory scope to validate operations stay within
            on_conflict: Strategy for handling filename conflicts.

        Raises:
            OSError: If rename operation fails.
        """
        old = normalize_path(old)
        new = normalize_path(new)
        
        # Validate both old and new paths are within scope
        if scope:
            validate_operation(old, scope, "rename source")
            validate_operation(new, scope, "rename destination")
        
        # 🐞 Glitch: Add conflict resolution to prevent accidental overwrites.
        # Previously, os.rename would silently overwrite existing files on
        # Unix systems. By using resolve_conflict, we ensure that renaming
        # follows the same safety patterns as move and copy operations.
        final_new = FileNamingManager.resolve_conflict(new, on_conflict)

        try:
            os.rename(old, final_new)
        except OSError as e:
            # 🛡️ Aegis: Re-raise the exception after logging.
            # Swallowing OSError (like PermissionError or FileNotFoundError)
            # is an anti-pattern that hides failures from callers. Re-raising
            # allows batch operations and workflows to correctly identify
            # and handle failed steps.
            logging.error("Rename failed for %s to %s: %s", old, final_new, e)
            raise
    
    @staticmethod
    def ensure_dir(path: str) -> None:
        """Create directory and all parent directories if they don't exist.
        
        Args:
            path: Directory path to create
        """
        # exist_ok=True prevents error if directory already exists
        os.makedirs(normalize_path(path), exist_ok=True)
    
    @staticmethod
    def remove_empty_dirs(root: str) -> None:
        """Recursively remove all empty directories under root.

        This method is now a declarative client of the batch processing framework.
        It defines "what" to do (remove empty directories) and delegates the "how"
        (iteration, checking, and removal) to the reusable `RemoveEmptyDirsStrategy`.
        
        Args:
            root: Root directory to start from
        """
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.patterns import run_batch_operation, RemoveEmptyDirsStrategy

        # ⚛️ Catalyst: The imperative logic has been replaced by a declarative
        # call to the batch processing framework. The `RemoveEmptyDirsStrategy`
        # now encapsulates all the logic for directory-based iteration and removal.
        strategy = RemoveEmptyDirsStrategy()
        run_batch_operation(root, strategy)
    
    @staticmethod
    def calculate_hash(path: str, algorithm: str = 'sha256') -> str:
        """Calculate hash of a file using specified algorithm.
        
        Args:
            path: File path to hash
            algorithm: Hash algorithm (sha256, md5, sha1, etc.)
        
        Returns:
            Hexadecimal hash string.

        Raises:
            ValueError: If the hash algorithm is unsupported.
            IOError: If the file cannot be read.
        """
        # 🛡️ Aegis: Harden against I/O and configuration errors.
        # This function is used in multiple places. We ensure that both
        # OS-level I/O issues and invalid algorithm choices are correctly
        # identified and logged before propagating the error.
        try:
            h = hashlib.new(algorithm)

            # Read file in chunks to handle large files efficiently
            with open(normalize_path(path), 'rb') as f:
                # Read 8KB at a time to avoid loading entire file into memory
                while chunk := f.read(8192):
                    h.update(chunk)

            return h.hexdigest()
        except ValueError as e:
            logging.error("Unsupported hash algorithm: %s", algorithm)
            raise ValueError(f"Unsupported hash algorithm '{algorithm}'. Please use a valid algorithm like 'sha256' or 'md5'.") from e
        except IOError as e:
            # Covers FileNotFoundError, PermissionError, and other OS-level I/O issues.
            logging.error("Failed to calculate hash for %s: %s", path, e)
            raise
    
    @staticmethod
    def batch_operation(directory: str, operation: Callable,
                       extensions: Optional[Tuple[str, ...]] = None,
                       recursive: bool = True) -> List[str]:
        """Apply an operation to multiple files matching criteria.

        This method is a client of the BatchProcessor framework. It delegates
        the core batch processing logic (iteration, filtering, error handling)
        to the reusable BatchProcessor class.

        Args:
            directory: Directory to process
            operation: Callable that takes a file_path as an argument.
            extensions: Optional tuple of file extensions to filter (e.g., ('.txt', '.md'))
            recursive: Whether to include subdirectories

        Returns:
            List of successfully processed file paths
        """
        # ⚛️ Catalyst: The imperative BatchProcessor has been replaced by a
        # declarative call to the batch processing framework.
        from core.patterns import run_batch_operation, CallableBatchStrategy

        def operation_wrapper(file_path: str) -> str:
            """Wraps the user-provided operation to return the file path."""
            operation(file_path)
            return file_path

        strategy = CallableBatchStrategy(
            operation=operation_wrapper,
            extensions=extensions
        )
        return run_batch_operation(directory, strategy, recursive=recursive)


# ⚛️ Catalyst: Generalization using the Strategy Pattern
# The classes below implement the Strategy Pattern for file copying. Instead of
# a monolithic class with multiple static methods, this pattern uses a collection
# of interchangeable "strategy" objects. This makes the system more flexible,
# extensible, and easier to test. A `FileCopyManager` is configured with one of
# these strategies to perform a specific copy operation.

class FileCopyManager:
    """Manages file copy operations using a pluggable, declarative batch strategy.

    This class is the main entry point for all file copying operations. It
    delegates the complex work of file iteration, filtering, and execution
    to the generalized batch processing framework, using specific `CopyBatchStrategy`
    implementations to define the desired behavior.

    This approach centralizes the copying logic and promotes a consistent,
    declarative, and extensible architecture.

    Usage:
        # Flatten copy
        FileCopyManager.copy(
            "/path/to/source",
            "/path/to/dest",
            strategy='flatten'
        )

        # Filtered copy
        FileCopyManager.copy(
            "/path/to/source",
            "/path/to/dest",
            strategy='filtered',
            min_size=1024,
            extensions=['.jpg', '.png']
        )
    """

    @staticmethod
    def copy(src_dir: str, dst_dir: str, strategy: str, **kwargs):
        """
        Copies files from a source to a destination directory using a specified strategy.

        Args:
            src_dir: The source directory.
            dst_dir: The destination directory.
            strategy: The name of the copy strategy to use ('flatten', 'preserve', 'filtered').
            **kwargs: Additional options for the chosen strategy (e.g., 'min_size').
        """
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.patterns import (
            run_batch_operation,
            FlattenCopyStrategy,
            PreserveStructureCopyStrategy,
            FilteredCopyStrategy
        )

        strategy_map = {
            'flatten': FlattenCopyStrategy(dst_dir=dst_dir, **kwargs),
            'preserve': PreserveStructureCopyStrategy(src_dir=src_dir, dst_dir=dst_dir, **kwargs),
            'filtered': FilteredCopyStrategy(src_dir=src_dir, dst_dir=dst_dir, **kwargs),
        }

        selected_strategy = strategy_map.get(strategy)
        if not selected_strategy:
            raise ValueError(f"Unknown copy strategy: {strategy}")

        # The `recursive` option is determined by the strategy's needs.
        # Flatten, Preserve, and Filtered are always recursive.
        recursive = strategy in ['flatten', 'filtered', 'preserve']

        return run_batch_operation(src_dir, selected_strategy, recursive=recursive)

    @staticmethod
    def copy_structure(src_dir: str, dst_dir: str) -> None:
        """
        Copies only the directory structure from source to destination.
        This operation is now a declarative client of the batch processing
        framework, using a strategy designed for directory-based iteration.
        """
        from core.patterns import run_batch_operation, StructureCopyStrategy

        strategy = StructureCopyStrategy(src_dir=src_dir, dst_dir=dst_dir)
        run_batch_operation(src_dir, strategy)


import time

class ConflictResolutionStrategy(ABC):
    """Defines the interface for strategies that resolve filename conflicts.

    This abstract base class is part of a Strategy Pattern that allows for
    interchangeable conflict resolution behaviors. Concrete implementations
    must provide a `resolve` method that takes a conflicting path and returns
    a new, unique path.
    """

    @abstractmethod
    def resolve(self, path: str) -> str:
        """Resolves a filename conflict for the given path.

        Args:
            path: The desired destination path that already exists.

        Returns:
            A new, unique file path.
        """
        pass

class NumberSuffixStrategy(ConflictResolutionStrategy):
    """Resolves filename conflicts by appending an incrementing number.

    If "path/to/file.txt" exists, this strategy will generate paths in the
    following sequence until a unique name is found:
    - "path/to/file_1.txt"
    - "path/to/file_2.txt"
    - "path/to/file_3.txt"
    ...and so on.
    """
    def resolve(self, path: str) -> str:
        base, filename = os.path.split(path)
        name, ext = os.path.splitext(filename)
        i = 1
        while True:
            new_path = os.path.join(base, f"{name}_{i}{ext}")
            if not os.path.exists(new_path):
                return new_path
            i += 1

class FailStrategy(ConflictResolutionStrategy):
    """Prevents overwrites by raising an error if the path already exists.

    This strategy implements a "fail-fast" approach. If the destination path
    is already taken, it aborts the operation immediately by raising a
    FileExistsError, ensuring that no files are ever overwritten.
    """
    def resolve(self, path: str) -> str:
        raise FileExistsError(f"Destination {path} already exists. Operation aborted.")

class TimestampSuffixStrategy(ConflictResolutionStrategy):
    """Resolves filename conflicts by appending a timestamp.

    This strategy generates a unique filename by appending a timestamp in
    'YYYYMMDDHHMMSS' format. If a conflict still exists (e.g., multiple
    operations in the same second), it appends an incrementing number to the
    timestamped name until a unique name is found.
    """
    def resolve(self, path: str) -> str:
        base, filename = os.path.split(path)
        name, ext = os.path.splitext(filename)
        timestamp = time.strftime("%Y%m%d%H%M%S")
        new_path = os.path.join(base, f"{name}_{timestamp}{ext}")

        if not os.path.exists(new_path):
            return new_path

        i = 1
        while True:
            suffixed_path = os.path.join(base, f"{name}_{timestamp}_{i}{ext}")
            if not os.path.exists(suffixed_path):
                return suffixed_path
            i += 1
class FileNamingManager:
    """Manages file naming operations, including conflict resolution and batch renaming.

    This class provides a centralized toolkit for handling common but complex filename
    manipulations. It is designed to be used statically and integrates with the
    FileSystemManager to ensure consistent and predictable behavior.

    Key functionalities include:
    - **Conflict Resolution**: Strategically handles cases where a destination file
      already exists, using patterns like appending number/timestamp suffixes or failing.
    - **Batch Renaming**: Applies a consistent naming strategy (e.g., adding a hash
      prefix) to all files in a directory.
    - **Prefix Management**: Adds styled prefixes to filenames.
    - **Restoration**: Reverts filenames to their original state using a generated map.

    The manager uses a strategy pattern for conflict resolution, allowing for flexible
    and extensible handling of filename clashes.
    """
    
    _strategy_map = {
        'number_suffix': NumberSuffixStrategy(),
        'fail': FailStrategy(),
        'timestamp_suffix': TimestampSuffixStrategy(),
    }

    @staticmethod
    def add_hash_prefix(directory: str) -> dict:
        """Renames files by adding a unique, randomly-generated hash prefix.

        This method uses a declarative batch strategy (`HashPrefixStrategy`) to
        prepend an 8-character hash prefix to each file in a directory. This
        is useful for obscuring filenames or preventing naming collisions.

        A `file_map.json` is created in the directory to map new names back to
        the originals, which can be used by `restore_from_map`.

        Args:
            directory: The directory containing files to be renamed.

        Returns:
            A dictionary mapping new filenames to original filenames.
        """
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.patterns import run_batch_operation, HashPrefixStrategy

        directory = normalize_path(directory)

        # The imperative logic is now fully encapsulated in the strategy.
        strategy = HashPrefixStrategy(directory=directory)
        run_batch_operation(directory, strategy, recursive=False)

        # The strategy holds the file map after execution.
        file_map = strategy.file_map

        # Save mapping to JSON file for later restoration.
        map_path = os.path.join(directory, 'file_map.json')
        with open(map_path, 'w') as f:
            json.dump(file_map, f, indent=4)

        return file_map

    @staticmethod
    def restore_from_map(directory: str, map_path: str) -> None:
        """Restores original filenames in a directory using a mapping file.

        This method reads a JSON map file where keys are the new (current) names
        and values are the original filenames. It then renames each file back
        to its original name.

        Args:
            directory: The directory containing the files to be restored.
            map_path: The full path to the JSON file containing the name mappings.
        """
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.patterns import run_batch_operation, RestoreFromMapStrategy

        directory = normalize_path(directory)

        try:
            with open(normalize_path(map_path), 'r') as f:
                file_map = json.load(f)
        except json.JSONDecodeError:
            logging.error(
                "Failed to restore filenames: map file at %s is corrupted.",
                map_path
            )
            return
        except FileNotFoundError:
            logging.error(
                "Failed to restore filenames: map file not found at %s.",
                map_path
            )
            return
        except PermissionError:
            logging.error(
                "Failed to restore filenames: permission denied for map file at %s.",
                map_path
            )
            return

        # 🛡️ Aegis: Harden against invalid JSON structure.
        # This prevents a crash if the map file is valid JSON but not the
        # expected dictionary type (e.g., it's a list or a string). An
        # AttributeError would otherwise occur when the strategy tries to
        # call `.items()` on a non-dictionary object.
        if not isinstance(file_map, dict):
            logging.error(
                "Failed to restore filenames: map file at %s is not a valid "
                "JSON object (dictionary).",
                map_path
            )
            return

        # ⚛️ Catalyst: The imperative file iteration has been replaced by a
        # declarative call to the batch processing framework. The restoration
        # logic is now encapsulated in the `RestoreFromMapStrategy`.
        strategy = RestoreFromMapStrategy(file_map, directory=directory)
        run_batch_operation(directory, strategy, recursive=False)
    
    @staticmethod
    def add_prefix(filename: str, prefix: str, style: str = 'full') -> str:
        """Adds a prefix to a filename with different styling options.

        This utility function constructs a new filename by prepending a prefix,
        allowing for different styles (e.g., full prefix or a short version).

        Args:
            filename: The original filename.
            prefix: The prefix string to add.
            style: The prefix style. Can be 'full' (the entire prefix),
                   'short' (first 3 characters), or 'none' (no prefix).
                   Defaults to 'full'.

        Returns:
            The filename with the specified prefix and style applied.
        """
        # Apply prefix style
        if style == 'none' or not prefix:
            return filename  # No prefix
        if style == 'short':
            prefix = prefix[:3]  # Use only first 3 characters

        # Add prefix with underscore separator
        return f"{prefix}_{filename}"

    @staticmethod
    def resolve_conflict(path: str, on_conflict: str = 'number_suffix') -> str:
        """Resolves a filename conflict if a path already exists.

        This method checks if a file exists at the given path. If it does, it
        delegates to a registered conflict resolution strategy to generate a new,
        unique path. If the path does not exist, it is returned unmodified.

        Args:
            path: The desired destination file path.
            on_conflict: The name of the strategy to use for conflict resolution.
                         Valid options are 'number_suffix', 'fail', 'timestamp_suffix'.
                         Defaults to 'number_suffix'.

        Returns:
            A unique, non-conflicting file path.

        Raises:
            ValueError: If an unknown `on_conflict` strategy is specified.
            FileExistsError: If the 'fail' strategy is used and the path exists.
        """
        if not os.path.exists(path):
            return path

        strategy = FileNamingManager._strategy_map.get(on_conflict)
        if not strategy:
            raise ValueError(f"Unknown conflict resolution strategy: {on_conflict}")

        resolved_path = strategy.resolve(path)
        logging.info(
            "File conflict resolved: path=%s strategy=%s new_path=%s",
            path,
            on_conflict,
            resolved_path
        )
        return resolved_path

from __future__ import annotations
"""Pattern-based file operations including renaming and filtering.

This module provides utilities for pattern matching and file operations based on
patterns, including regex support, size filtering, and batch operations.
"""
import os
import re
import logging
import time
import hashlib
import inspect
import warnings
import yaml
import random
import string
from typing import Optional, Callable, List, Iterable, Dict, Any
from abc import ABC, abstractmethod
from utils.path_utils import normalize_path, iter_files


# ⚛️ Catalyst: Generalization using the Strategy Pattern for Pattern Matching
# The classes below define a framework for text matching. Instead of a boolean
# flag (`use_regex`), this pattern uses interchangeable "strategy" objects,
# each responsible for a specific matching algorithm (e.g., simple, regex).
# This makes the system more flexible, extensible, and self-documenting.

class MatchingStrategy(ABC):
    """Abstract base class for all text matching and replacement strategies."""
    @abstractmethod
    def match(self, text: str, pattern: str) -> bool:
        """Check if text matches pattern."""
        pass

    @abstractmethod
    def replace(self, text: str, pattern: str, replacement: str) -> str:
        """Replace pattern in text with replacement."""
        pass


class SimpleMatchingStrategy(MatchingStrategy):
    """A strategy for simple, literal string matching."""
    def match(self, text: str, pattern: str) -> bool:
        return pattern in text

    def replace(self, text: str, pattern: str, replacement: str) -> str:
        return text.replace(pattern, replacement)


class RegexMatchingStrategy(MatchingStrategy):
    """A strategy for regular expression-based matching."""
    def match(self, text: str, pattern: str) -> bool:
        return bool(re.search(pattern, text))

    def replace(self, text: str, pattern: str, replacement: str) -> str:
        return re.sub(pattern, replacement, text)


# ⚛️ Catalyst: Extraction Framework
# This framework generalizes the extraction of structured or unstructured data
# from text. By decoupling the extraction logic from the specific use case,
# we create a reusable tool for filename parsing, content extraction, and more.

class ExtractionStrategy(ABC):
    """Abstract base class for all data extraction strategies."""
    @abstractmethod
    def extract_list(self, text: str, pattern: str) -> List[str]:
        """Extracts a list of all matching substrings."""
        pass

    @abstractmethod
    def extract_groups(self, text: str, pattern: str) -> Dict[str, str]:
        """Extracts named groups from the first match as a dictionary."""
        pass


class RegexExtractionStrategy(ExtractionStrategy):
    """A strategy for regex-based data extraction."""
    def extract_list(self, text: str, pattern: str) -> List[str]:
        """Uses re.findall to extract all occurrences of the pattern."""
        return re.findall(pattern, text)

    def extract_groups(self, text: str, pattern: str) -> Dict[str, str]:
        """Uses re.search and groupdict to extract named capture groups."""
        match = re.search(pattern, text)
        return match.groupdict() if match else {}


class LineExtractionStrategy(ExtractionStrategy):
    """
    A strategy for extracting lines from text.
    Useful for comparing requirements.txt, .env files, or simple lists.
    """
    def extract_list(self, text: str, pattern: str = None) -> List[str]:
        """
        Extracts non-empty, stripped lines.
        The pattern argument is ignored.
        """
        return [line.strip() for line in text.splitlines() if line.strip()]

    def extract_groups(self, text: str, pattern: str) -> Dict[str, str]:
        """Not supported for line extraction."""
        return {}


class PatternContext:
    """A context for executing a pattern matching strategy.

    This class delegates the matching and replacement logic to a configured
    `MatchingStrategy` object, decoupling the client code from the specific
    implementation of the matching algorithm.
    """
    def __init__(self, strategy: MatchingStrategy):
        if not isinstance(strategy, MatchingStrategy):
            raise TypeError("Strategy must be a valid MatchingStrategy instance.")
        self.strategy = strategy

    def match(self, text: str, pattern: str) -> bool:
        """Check if text matches pattern using the configured strategy."""
        return self.strategy.match(text, pattern)

    def replace(self, text: str, pattern: str, replacement: str) -> str:
        """Replace pattern in text using the configured strategy."""
        return self.strategy.replace(text, pattern, replacement)


class SizeFilter:
    """Filter files by size with human-readable size parsing.
    
    Provides utilities for parsing size strings (e.g., "10MB") and filtering
    files based on size ranges.
    """
    
    @staticmethod
    def parse_size(size_str: str) -> int:
        """Parse human-readable size string to bytes.
        
        Supports formats like:
        - "10MB" -> 10485760 bytes
        - "500KB" -> 512000 bytes
        - "2GB" -> 2147483648 bytes
        - "1024" -> 1024 bytes (no suffix)
        
        Args:
            size_str: Size string to parse
        
        Returns:
            Size in bytes

        Raises:
            ValueError: If the size string format is invalid.
        """
        if not size_str:
            return 0
        
        # 🛡️ Aegis: Harden against whitespace and non-integer values.
        s = str(size_str).strip().upper()
        
        try:
            # Define multipliers for each suffix
            if s.endswith('KB'):
                return int(float(s[:-2].strip()) * 1024)
            if s.endswith('MB'):
                return int(float(s[:-2].strip()) * 1024 * 1024)
            if s.endswith('GB'):
                return int(float(s[:-2].strip()) * 1024 * 1024 * 1024)

            # No suffix, assume bytes
            return int(float(s))
        except (ValueError, TypeError) as e:
            # 🛡️ Aegis: Provide a clearer error message for invalid formats.
            raise ValueError(
                f"Invalid size format: '{size_str}'. Expected a number optionally "
                "followed by KB, MB, or GB (e.g., '10MB', '1.5 GB')."
            ) from e
    
    @staticmethod
    def in_range(file_path: str, min_size: int = 0, max_size: int = float('inf')) -> bool:
        """Check if file size is within specified range.
        
        Args:
            file_path: Path to file to check
            min_size: Minimum size in bytes (inclusive)
            max_size: Maximum size in bytes (inclusive)
        
        Returns:
            True if file size is within range, False otherwise
        """
        # Get file size and check if it's within range
        size = os.path.getsize(file_path)
        return min_size <= size <= max_size


# ⚛️ Catalyst: Generalization of the Batch Processor Pattern
# The framework below abstracts the entire lifecycle of a batch processing job,
# from configuration to execution. It combines the Strategy and Declarative
# Abstraction patterns to create a powerful, reusable, and extensible system.
#
# Principles applied:
# - Strategy Pattern: The `BatchStrategy` class defines a contract for
#   different batch operations (e.g., conversion, trimming). Each concrete
#   strategy encapsulates the logic for a specific task.
# - Declarative Abstraction: Instead of manually setting up a `BatchProcessor`
#   with imperative code, a client creates a `BatchStrategy` object and passes
#   it to the `run_batch_operation` function. This separates the "what" from
#   the "how."
# - Composition: The `run_batch_operation` function composes a strategy with
#   a `BatchProcessor` to execute the job.


class BatchStrategy(ABC):
    """Abstract base class for defining a batch processing strategy.

    This class defines the contract for a batch operation, encapsulating the
    core logic, configuration, and file filtering for a specific task.
    """
    def __init__(self, **kwargs):
        self.options = kwargs

    @abstractmethod
    def execute(self, file_path: str) -> Optional[str]:
        """Defines the core operation to be performed on a single file.

        Args:
            file_path: The path to the file to process.

        Returns:
            A result string (e.g., output path) or None if no action was taken.
        """
        pass

    def filter(self, file_path: str) -> bool:
        """Determines if a file should be processed by the strategy.

        Args:
            file_path: The path to the file to check.

        Returns:
            True if the file should be processed, False otherwise.
        """
        return True # Default to processing all files

    def get_extensions(self) -> Optional[Iterable[str]]:
        """Returns the file extensions this strategy should operate on.

        Returns:
            An iterable of strings (e.g., ['.jpg', '.png']) or None to
            process all files.
        """
        return None

    def finalize(self) -> None:
        """
        An optional finalization step that is called after all items in the
        batch have been processed. This is useful for tasks that require a
        concluding action, such as writing aggregated data to a file.
        """
        pass

    def run(self, directory: str, recursive: bool = False, error_handler: Optional[Callable[[str, Exception], None]] = None) -> List[str]:
        """Default execution method for file-based batch strategies.

        This method uses the BatchProcessor to iterate over files and execute
        the strategy's logic. Strategies that need to iterate over something
        other than files (e.g., directories) can override this method.
        """
        processor = BatchProcessor(
            directory,
            self.execute,
            self.filter,
            strategy=self,
            extensions=self.get_extensions(),
            recursive=recursive,
            error_handler=error_handler,
            on_success=getattr(self, 'on_success', None)
        )
        return processor.run()


class BatchPipeline(BatchStrategy):
    """
    A composite batch strategy that executes a sequence of other strategies.
    This allows for multi-stage batch processing on the same directory.
    """
    def __init__(self, steps: List[BatchStrategy], **kwargs):
        super().__init__(**kwargs)
        self.steps = steps

    def run(self, directory: str, recursive: bool = False, **kwargs) -> List[str]:
        """Runs each strategy in the pipeline sequentially."""
        all_results = []
        for step in self.steps:
            if not isinstance(step, BatchStrategy):
                raise TypeError(f"Pipeline step {step} is not a valid BatchStrategy.")
            # Delegate to each step's run method
            results = step.run(directory, recursive=recursive, **kwargs)
            all_results.extend(results)
        return all_results

    def execute(self, file_path: str) -> Optional[str]:
        """
        Execute is not used directly by BatchPipeline.run, as it delegates
        to the run() methods of its component strategies.
        """
        return None


class CallableBatchStrategy(BatchStrategy):
    """
    A generic batch strategy that wraps any callable operation.

    This strategy allows any function to be used as a batch operation,
    providing a powerful mechanism for creating ad-hoc or reusable batch jobs
    without creating a new strategy class for each one. It dynamically inspects
    the target function's signature to pass only the arguments it can accept.
    """
    def __init__(self, operation: Callable, extensions: Optional[Iterable[str]] = None, on_success: Optional[Callable[[str, str], None]] = None, **kwargs):
        super().__init__(**kwargs)
        if not callable(operation):
            raise TypeError("The 'operation' must be a callable function.")
        self.operation = operation
        self._extensions = extensions
        self.on_success = on_success

    def execute(self, file_path: str) -> Optional[str]:
        """
        Executes the wrapped callable with intelligent argument filtering.
        """
        sig = inspect.signature(self.operation)
        has_kwargs = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )

        if has_kwargs:
            filtered_options = self.options
        else:
            valid_args = {p.name for p in sig.parameters.values()}
            # 'input_path' is the common first argument for these operations
            valid_args.add('input_path')
            filtered_options = {k: v for k, v in self.options.items() if k in valid_args}

        # The first argument is always the file_path
        return self.operation(file_path, **filtered_options)

    def get_extensions(self) -> Optional[Iterable[str]]:
        """Returns the configured file extensions for filtering."""
        return self._extensions


class PatternMatchingBatchStrategy(BatchStrategy):
    """A base strategy for batch operations that filter files based on a pattern."""
    def __init__(self, pattern: str, strategy: MatchingStrategy, **kwargs):
        super().__init__(**kwargs)
        self.pattern = pattern
        self.matcher = PatternContext(strategy)

    def filter(self, file_path: str) -> bool:
        """Filters files based on whether their name matches the pattern."""
        filename = os.path.basename(file_path)
        return self.matcher.match(filename, self.pattern)


class RenameBatchStrategy(PatternMatchingBatchStrategy):
    """A batch strategy for renaming files based on a pattern."""
    def __init__(self, pattern: str, replacement: str, strategy: MatchingStrategy, **kwargs):
        super().__init__(pattern, strategy, **kwargs)
        self.replacement = replacement
        self.renamed_count = 0

    def execute(self, file_path: str) -> Optional[str]:
        """Renames a single file by replacing a pattern in its name."""
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.filesystem import FileSystemManager

        dirpath = os.path.dirname(file_path)
        filename = os.path.basename(file_path)

        new_filename = self.matcher.replace(filename, self.pattern, self.replacement)

        # This check is a critical safeguard. Although the filter method pre-selects
        # files, the replacement logic might result in no actual change to the
        # filename. This ensures we only perform a file operation when necessary.
        if new_filename != filename:
            new_path = os.path.join(dirpath, new_filename)
            FileSystemManager.rename_file(
                file_path, new_path,
                self.options.get('directory'),
                on_conflict=self.options.get('on_conflict', 'number_suffix')
            )
            self.renamed_count += 1
            return new_path
        return None


class CallableRenameStrategy(BatchStrategy):
    """A batch strategy for renaming files using a callable naming function."""
    def __init__(self, naming_strategy: Callable[[str], str], **kwargs):
        super().__init__(**kwargs)
        self.naming_strategy = naming_strategy
        self.file_map = {}

    def execute(self, file_path: str) -> Optional[str]:
        """Applies the naming strategy to a single file and renames it."""
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.filesystem import FileSystemManager

        dirpath = os.path.dirname(file_path)
        filename = os.path.basename(file_path)

        new_filename = self.naming_strategy(filename)

        if new_filename != filename:
            new_path = os.path.join(dirpath, new_filename)
            # Use the directory from options for security validation
            FileSystemManager.rename_file(
                file_path, new_path,
                self.options.get('directory'),
                on_conflict=self.options.get('on_conflict', 'number_suffix')
            )
            self.file_map[new_filename] = filename
            return new_path
        return None


class RemoveBatchStrategy(PatternMatchingBatchStrategy):
    """A batch strategy for removing files based on a pattern."""
    def __init__(self, pattern: str, strategy: MatchingStrategy, **kwargs):
        super().__init__(pattern, strategy, **kwargs)
        self.removed_count = 0

    def execute(self, file_path: str) -> Optional[str]:
        """Removes a single file."""
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.filesystem import FileSystemManager

        # Use the directory from options for security validation
        FileSystemManager.remove_file(file_path, self.options.get('directory'))
        self.removed_count += 1
        return file_path


class RestoreFromMapStrategy(BatchStrategy):
    """A batch strategy for restoring filenames from a map."""
    def __init__(self, file_map: Dict[str, str], **kwargs):
        super().__init__(**kwargs)
        self.file_map = file_map
        # For efficient lookup, create a set of the new filenames (the keys)
        self.files_to_restore = set(self.file_map.keys())

    def filter(self, file_path: str) -> bool:
        """Filters files to only include those present in the restoration map."""
        filename = os.path.basename(file_path)
        return filename in self.files_to_restore

    def execute(self, file_path: str) -> Optional[str]:
        """Restores a single file to its original name using the map."""
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.filesystem import FileSystemManager

        dirpath = os.path.dirname(file_path)
        filename = os.path.basename(file_path)

        original_filename = self.file_map.get(filename)

        if original_filename:
            new_path = os.path.join(dirpath, original_filename)
            # 🐞 Glitch: No try/except needed here.
            # The underlying FileSystemManager.rename_file operation is now
            # resilient to missing files, so this operation will not raise
            # a FileNotFoundError. The redundant check has been removed.
            FileSystemManager.rename_file(
                file_path, new_path,
                self.options.get('directory'),
                on_conflict=self.options.get('on_conflict', 'number_suffix')
            )
            return new_path
        return None


class OrganizeByPatternStrategy(BatchStrategy):
    r"""
    A batch strategy for reorganizing files into a structured directory
    hierarchy based on a filename pattern and a destination template.

    Example:
        pattern: r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<rest>.*)"
        dest_template: "{year}/{month}/{rest}"
        "2023-10-file.txt" -> "2023/10/file.txt"
    """
    def __init__(self, pattern: str, dest_template: str, strategy: ExtractionStrategy = None, **kwargs):
        super().__init__(**kwargs)
        self.pattern = pattern
        self.dest_template = dest_template
        self.extractor = strategy or RegexExtractionStrategy()

    def execute(self, file_path: str) -> Optional[str]:
        """Reorganizes a single file based on the pattern and template."""
        from core.filesystem import FileSystemManager

        filename = os.path.basename(file_path)
        groups = self.extractor.extract_groups(filename, self.pattern)

        if not groups:
            return None

        # Add the original filename to groups for use in the template
        if 'filename' not in groups:
            groups['filename'] = filename

        try:
            # Build the relative destination path from the template
            rel_dest_path = self.dest_template.format(**groups)
            # Use the directory from options or parent of src as base
            base_dir = self.options.get('directory') or os.path.dirname(os.path.dirname(file_path))
            dest_path = os.path.join(base_dir, rel_dest_path)

            # Ensure destination directory exists
            FileSystemManager.ensure_dir(os.path.dirname(dest_path))

            # Move the file
            FileSystemManager.move_file(file_path, dest_path, base_dir)
            return dest_path
        except (KeyError, ValueError) as e:
            logging.error(f"Failed to format destination template for {filename}: {e}")
            return None


class SetAnalysisStrategy(BatchStrategy):
    """
    A batch strategy for performing set-based analysis across multiple files.
    It extracts items from each file and compares them to the union of all
    extracted items, identifying missing, unique, and common elements.
    """
    def __init__(self, pattern: str, strategy: ExtractionStrategy = None, **kwargs):
        """
        Initializes the SetAnalysisStrategy.

        Args:
            pattern: The pattern to use for extraction (e.g., regex).
            strategy: The ExtractionStrategy to use.
            **kwargs: Options:
                - verbose: If True, print a report in finalize() (default: True).
                - show_unique: If True, include unique items in the report.
                - show_common: If True, include common items in the report.
                - report_limit: Max items to show per category (default: 20).
        """
        super().__init__(**kwargs)
        self.pattern = pattern
        self.extractor = strategy or RegexExtractionStrategy()
        self.data: Dict[str, set[str]] = {}
        self.summary: Dict[str, Any] = {}

    def execute(self, file_path: str) -> Optional[str]:
        """Extracts items from a single file and stores them in a set."""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            items = self.extractor.extract_list(content, self.pattern)
            self.data[file_path] = set(items)
            return file_path
        except Exception as e:
            logging.error(f"Error reading {file_path} for set analysis: {e}")
            return None

    def finalize(self) -> None:
        """Performs cross-file analysis and prints/stores the summary."""
        if not self.data:
            logging.warning("No data collected for set analysis.")
            return

        all_items = set().union(*self.data.values())
        common_items = set.intersection(*self.data.values())

        analysis = {}
        for file_path, items in self.data.items():
            other_items = set().union(*(v for k, v in self.data.items() if k != file_path))
            analysis[file_path] = {
                "missing": sorted(all_items - items),
                "unique": sorted(items - other_items),
                "count": len(items)
            }

        self.summary = {
            "total_files": len(self.data),
            "total_unique_items": len(all_items),
            "common_items_count": len(common_items),
            "common_items": sorted(common_items),
            "analysis": analysis
        }

        if self.options.get('verbose', True):
            self._print_report(all_items, common_items, analysis)

    def _print_report(self, all_items, common_items, analysis):
        """Prints a human-readable report of the set analysis results."""
        limit = self.options.get('report_limit', 20)
        print("\n" + "="*60)
        print("⚛️ Catalyst: SET ANALYSIS REPORT")
        print("="*60)
        print(f"Total files processed: {len(self.data)}")
        print(f"Total unique items found: {len(all_items)}")
        print(f"Common items (in all files): {len(common_items)}")

        if self.options.get('show_common', False) and common_items:
            print(f"\nCommon items (showing up to {limit}):")
            for item in list(sorted(common_items))[:limit]:
                print(f"  - {item}")
            if len(common_items) > limit:
                print(f"  ... and {len(common_items) - limit} more")

        print("-" * 60)
        for file_path, data in analysis.items():
            fname = os.path.basename(file_path)
            print(f"FILE: {fname} ({data['count']} items)")

            missing = data['missing']
            if missing:
                print(f"  Missing from this file ({len(missing)}):")
                for item in missing[:limit]:
                    print(f"    - {item}")
                if len(missing) > limit:
                    print(f"    ... and {len(missing) - limit} more")

            unique = data['unique']
            if self.options.get('show_unique', False) and unique:
                print(f"  Unique to this file ({len(unique)}):")
                for item in unique[:limit]:
                    print(f"    - {item}")
                if len(unique) > limit:
                    print(f"    ... and {len(unique) - limit} more")
            print()
        print("="*60 + "\n")


class CombineYAMLStrategy(BatchStrategy):
    """
    A batch strategy for combining multiple YAML files into a single file.
    """
    def __init__(self, output_file: str, **kwargs):
        super().__init__(**kwargs)
        self.output_file = output_file
        self.saved_output_path: Optional[str] = None
        self.combined_data = {}

    def get_extensions(self) -> Optional[Iterable[str]]:
        """Restrict batch scanning to YAML files."""
        return ('.yml', '.yaml')

    def filter(self, file_path: str) -> bool:
        """Skip the target output file so it is never merged into itself."""
        return os.path.normcase(os.path.abspath(file_path)) != os.path.normcase(os.path.abspath(self.output_file))

    def execute(self, file_path: str) -> Optional[str]:
        """Reads a YAML file and adds its content to the combined_data dict."""
        file_key = os.path.splitext(os.path.basename(file_path))[0]
        try:
            with open(file_path, 'r') as file:
                data = yaml.safe_load(file) or {}
                self.combined_data[file_key] = data
                return file_path  # Return the path to indicate success
        except Exception as e:
            logging.error(f"Error reading YAML file {file_path}: {e}")
            return None

    def finalize(self) -> None:
        """Writes the combined data to the output YAML file."""
        self.saved_output_path = None
        if not self.combined_data:
            logging.warning("No YAML data was combined; output file will not be created.")
            return

        output_path = self.output_file
        if os.path.exists(output_path):
            random_suffix = ''.join(random.choices(string.ascii_letters + string.digits, k=6))
            base, ext = os.path.splitext(output_path)
            output_path = f"{base}_{random_suffix}{ext}"

        try:
            with open(output_path, 'w') as file:
                yaml.dump(self.combined_data, file, default_flow_style=False)
            self.saved_output_path = output_path
            logging.info(f"Combined YAML saved as {output_path}")
        except Exception as e:
            logging.error(f"Error writing combined YAML file: {e}")


class HashPrefixStrategy(BatchStrategy):
    """A batch strategy for renaming files by adding a hash prefix."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.file_map = {}

    def execute(self, file_path: str) -> Optional[str]:
        """Adds a hash prefix to a single file and renames it."""
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.filesystem import FileSystemManager

        dirpath = os.path.dirname(file_path)
        filename = os.path.basename(file_path)

        if filename == "file_map.json":
            return None # Skip the map file itself

        hash_prefix = hashlib.sha256(os.urandom(64)).hexdigest()[:8]
        new_filename = f"{hash_prefix}_{filename}"
        new_path = os.path.join(dirpath, new_filename)

        # Use the directory from options for security validation
        FileSystemManager.rename_file(
            file_path, new_path,
            self.options.get('directory'),
            on_conflict=self.options.get('on_conflict', 'number_suffix')
        )
        self.file_map[new_filename] = filename
        return new_path


class CopyBatchStrategy(BatchStrategy):
    """A base batch strategy for copying files."""

    def __init__(self, dst_dir: str, **kwargs):
        super().__init__(**kwargs)
        self.dst_dir = normalize_path(dst_dir)
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.filesystem import FileSystemManager
        FileSystemManager.ensure_dir(self.dst_dir)

    @abstractmethod
    def execute(self, file_path: str) -> Optional[str]:
        """Copies a single file to the destination."""
        pass


class FlattenCopyStrategy(CopyBatchStrategy):
    """Batch strategy to copy all files to a single destination directory."""
    def execute(self, file_path: str) -> Optional[str]:
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.filesystem import FileSystemManager
        FileSystemManager.copy_file(file_path, self.dst_dir)
        return os.path.join(self.dst_dir, os.path.basename(file_path))


class PreserveStructureCopyStrategy(CopyBatchStrategy):
    """Batch strategy to copy files while preserving the directory structure."""
    def __init__(self, src_dir: str, dst_dir: str, **kwargs):
        super().__init__(dst_dir, **kwargs)
        self.src_dir = normalize_path(src_dir)

    def execute(self, file_path: str) -> Optional[str]:
        # ⚛️ Catalyst: Use a local import to avoid circular dependencies.
        from core.filesystem import FileSystemManager
        rel_path = os.path.relpath(os.path.dirname(file_path), self.src_dir)
        dest_folder = os.path.join(self.dst_dir, rel_path)
        FileSystemManager.ensure_dir(dest_folder)
        FileSystemManager.copy_file(file_path, dest_folder)
        return os.path.join(dest_folder, os.path.basename(file_path))


class StructureCopyStrategy(CopyBatchStrategy):
    """Batch strategy to copy only the directory structure, no files."""
    def __init__(self, src_dir: str, dst_dir: str, **kwargs):
        super().__init__(dst_dir, **kwargs)
        self.src_dir = normalize_path(src_dir)

    def execute(self, dir_path: str) -> Optional[str]:
        """Creates a corresponding directory in the destination."""
        from core.filesystem import FileSystemManager
        rel_path = os.path.relpath(dir_path, self.src_dir)
        dest_path = os.path.join(self.dst_dir, rel_path)
        FileSystemManager.ensure_dir(dest_path)
        return dest_path

    def run(self, directory: str, **kwargs) -> List[str]:
        """Overrides the default run to iterate over directories."""
        results = []
        for root, dirs, _ in os.walk(directory):
            for d in dirs:
                dir_path = os.path.join(root, d)
                try:
                    # 🛡️ Aegis: Wrap the filter call in the try/except block.
                    # This protects directory-based batch operations from crashing
                    # if a filter implementation raises an unexpected exception.
                    if self.filter(dir_path):
                        result = self.execute(dir_path)
                        if result:
                            results.append(result)
                except Exception as e:
                    logging.error("Error processing directory %s: %s", dir_path, e)
        return results


class FilteredCopyStrategy(PreserveStructureCopyStrategy):
    """Batch strategy to copy files that match size and extension criteria."""
    def __init__(self, src_dir: str, dst_dir: str, min_size: int = 0,
                 max_size: int = float('inf'),
                 extensions: Optional[List[str]] = None,
                 **kwargs):
        super().__init__(src_dir, dst_dir, **kwargs)
        self.min_size = min_size
        self.max_size = max_size
        self._extensions = extensions

    def filter(self, file_path: str) -> bool:
        file_size = os.path.getsize(file_path)
        if not (self.min_size <= file_size <= self.max_size):
            return False
        return super().filter(file_path)

    def get_extensions(self) -> Optional[List[str]]:
        return self._extensions


class FilteringBatchStrategy(BatchStrategy):
    """A batch strategy for collecting files that match a predicate."""
    def __init__(self, predicate: Callable[[str], bool], **kwargs):
        super().__init__(**kwargs)
        if not callable(predicate):
            raise TypeError("The 'predicate' must be a callable function.")
        self.predicate = predicate

    def filter(self, file_path: str) -> bool:
        """Uses the provided predicate to filter files."""
        return self.predicate(file_path)

    def execute(self, file_path: str) -> Optional[str]:
        """Returns the file path for collection, as no operation is needed."""
        return file_path


def run_batch_operation(
    directory: str,
    strategy: BatchStrategy,
    *,
    recursive: bool = False,
    error_handler: Optional[Callable[[str, Exception], None]] = None
) -> List[str]:
    """Runs a batch operation using a declarative strategy.

    This function is the main entry point for the batch processing framework.
    It takes a strategy object that defines what to do and delegates the
    execution to the strategy itself. This decouples the client from the
    underlying iteration logic.

    Args:
        directory: The target directory for the batch job.
        strategy: The configured `BatchStrategy` object defining the operation.
        recursive: If True, process subdirectories recursively.
        error_handler: An optional function for custom error handling.

    Returns:
        A list of results from the batch operation.
    """
    if not isinstance(strategy, BatchStrategy):
        raise TypeError("The provided strategy is not a valid BatchStrategy instance.")

    return strategy.run(directory, recursive=recursive, error_handler=error_handler)


def run_batch_on_files(
    file_paths: Iterable[str],
    strategy: BatchStrategy,
    *,
    error_handler: Optional[Callable[[str, Exception], None]] = None
) -> List[str]:
    """Runs a batch strategy on a specific list of file paths.

    This utility allows for applying a strategy to a targeted set of files
    instead of an entire directory.

    Args:
        file_paths: An iterable of file paths to process.
        strategy: The configured `BatchStrategy` object.
        error_handler: An optional function for custom error handling.

    Returns:
        A list of results from the batch operation.
    """
    if not isinstance(strategy, BatchStrategy):
        raise TypeError("The provided strategy is not a valid BatchStrategy instance.")

    processed_files = []
    error_handler = error_handler or (lambda f, e: logging.error("Error processing %s: %s", f, e))

    for file_path in file_paths:
        file_path = normalize_path(file_path)
        if not os.path.isfile(file_path):
            continue

        try:
            if not strategy.filter(file_path):
                continue
            result = strategy.execute(file_path)
            if result:
                processed_files.append(result)
        except Exception as e:
            error_handler(file_path, e)

    if hasattr(strategy, 'finalize'):
        try:
            strategy.finalize()
        except Exception as e:
            logging.error("Error during strategy finalization: %s", e)

    return processed_files


class BatchProcessor:
    """
    A generic batch processor for applying an operation to files in a directory.

    This class encapsulates the logic for:
    - Iterating through a directory (recursively or not).
    - Filtering files based on a list of allowed extensions.
    - Applying a user-defined operation to each matching file.
    - Handling errors gracefully without stopping the entire batch.
    - Collecting and returning the results.
    """

    def __init__(self,
                 directory: str,
                 operation: Callable[[str], Optional[str]],
                 filter_func: Callable[[str], bool],
                 *,
                 strategy: Optional[BatchStrategy] = None,
                 extensions: Optional[Iterable[str]] = None,
                 recursive: bool = False,
                 error_handler: Optional[Callable[[str, Exception], None]] = None,
                 on_success: Optional[Callable[[str, str], None]] = None):
        """
        Initializes the BatchProcessor.

        Args:
            directory: The target directory to process.
            operation: A function that takes a file path and returns a result string or None.
            filter_func: A function that takes a file path and returns True if it should be processed.
            strategy: An optional strategy instance. If provided, its `finalize`
                      method will be called after processing.
            extensions: An optional iterable of file extensions to include. If None, all files are processed.
            recursive: If True, process subdirectories recursively.
            error_handler: An optional function for custom error handling.
        """
        self.directory = directory
        self.operation = operation
        self.filter = filter_func
        self.strategy = strategy
        self.extensions = tuple(ext.lower() for ext in extensions) if extensions else None
        self.recursive = recursive
        self.error_handler = error_handler or self._default_error_handler
        self.on_success = on_success

    def _default_error_handler(self, file_path: str, exception: Exception) -> None:
        """Logs errors if no custom error handler is provided."""
        logging.error("Error processing %s: %s", file_path, exception)

    def run(self) -> List[str]:
        """
        Executes the batch processing job.

        Returns:
            A list of the results returned by the operation for each
            successfully processed file.
        """
        # 📡 Trace: Log the start of the batch operation with its configuration context.
        logging.info(
            "Batch operation starting.",
            extra={'props': {
                'directory': self.directory,
                'recursive': self.recursive,
                'extensions': self.extensions
            }}
        )
        start_time = time.perf_counter()
        processed_files = []
        for file_path in iter_files(self.directory, include_subfolders=self.recursive):
            if self.extensions and not file_path.lower().endswith(self.extensions):
                continue

            try:
                # 🛡️ Aegis: Move the filter call inside the try/except block.
                # This ensures that any exceptions raised during filtering (e.g.,
                # due to missing files or permission issues during size checks)
                # are caught and handled, preventing the entire batch operation
                # from crashing.
                if not self.filter(file_path):
                    continue

                result = self.operation(file_path)
                if result:
                    processed_files.append(result)
                    if self.on_success:
                        self.on_success(file_path, result)
            except Exception as e:
                self.error_handler(file_path, e)

        if self.strategy and hasattr(self.strategy, 'finalize'):
            try:
                # 🛡️ Aegis: Wrap finalization in try/except to prevent crashes after
                # all items have been processed. This ensures that a failure in
                # a cleanup or aggregation step doesn't lose the record of
                # successfully processed items.
                self.strategy.finalize()
            except Exception as e:
                logging.error("Error during strategy finalization: %s", e)

        # 📡 Trace: Log the completion of the batch operation with performance metrics.
        duration = time.perf_counter() - start_time
        logging.info(
            "Batch operation completed.",
            extra={'props': {
                'directory': self.directory,
                'duration_seconds': round(duration, 4),
                'processed_count': len(processed_files)
            }}
        )

        return processed_files


# Media file extensions for categorization, used by FlatteningBatchStrategy
MEDIA_EXTENSIONS = {
    'images': ['.jpg', '.jpeg', '.png', '.gif', '.bmp'],
    'videos': ['.mp4', '.mov', '.avi', '.mkv'],
    'audio': ['.mp3', '.wav', '.ogg', '.flac']
}


class FlatteningBatchStrategy(BatchStrategy):
    """
    A batch strategy for flattening a directory structure by moving files
    to a top-level directory with optional categorization and prefixing.
    """
    def __init__(self, directory: str, categorize: bool = False, prefix_style: str = 'full', prefix_depth: int | str = 1, **kwargs):
        super().__init__(**kwargs)
        self.directory = normalize_path(directory)
        self.categorize = categorize
        self.prefix_style = prefix_style
        self.prefix_depth = prefix_depth

    def execute(self, file_path: str) -> Optional[str]:
        """Moves a single file to its flattened destination."""
        # Local imports to avoid circular dependencies
        from core.filesystem import FileSystemManager, FileNamingManager

        # Don't move files already in the root directory
        if os.path.dirname(file_path) == self.directory:
            return None

        # Determine destination directory
        if self.categorize:
            ext = os.path.splitext(file_path)[1].lower()
            dest_subdir = "other"
            for cat, exts in MEDIA_EXTENSIONS.items():
                if ext in exts:
                    dest_subdir = cat
                    break
            dest_dir = os.path.join(self.directory, dest_subdir)
            FileSystemManager.ensure_dir(dest_dir)
        else:
            dest_dir = self.directory

        # Determine destination filename with prefix
        filename = os.path.basename(file_path)

        # Determine prefix based on depth
        parent_dir = os.path.dirname(file_path)
        prefixes = []
        depth = 0
        curr = parent_dir

        while curr != self.directory and (self.prefix_depth == 'all' or depth < int(self.prefix_depth)):
            prefixes.append(os.path.basename(curr))
            curr = os.path.dirname(curr)
            depth += 1

        prefixes.reverse()
        prefix = "_".join(prefixes) if prefixes else ""

        dest_filename = FileNamingManager.add_prefix(filename, prefix, self.prefix_style)

        # Final destination path with conflict resolution
        dest_path = FileNamingManager.resolve_conflict(
            os.path.join(dest_dir, dest_filename)
        )

        # Move the file
        FileSystemManager.move_file(file_path, dest_path, self.directory)
        return dest_path


class MoveFileStrategy(BatchStrategy):
    """
    A batch strategy for moving and renaming files from a source to a
    destination directory, mirroring the logic of the original `move-files.py`.
    """
    def __init__(self, src_dir: str, dst_dir: str, **kwargs):
        super().__init__(**kwargs)
        self.src_dir = normalize_path(src_dir)
        self.dst_dir = normalize_path(dst_dir)
        # Local import to avoid circular dependency at module load time.
        from core.filesystem import FileSystemManager
        FileSystemManager.ensure_dir(self.dst_dir)

    def execute(self, file_path: str) -> Optional[str]:
        """Moves and renames a single file to the destination."""
        # Local import to avoid circular dependency.
        from core.filesystem import FileSystemManager

        # Construct the new filename based on its path relative to the source dir
        # e.g., input/sub/file.txt -> sub-file.txt
        relative_path = os.path.relpath(file_path, self.src_dir)
        new_filename_parts = relative_path.split(os.sep)
        new_filename = "-".join(new_filename_parts)

        dest_path = os.path.join(self.dst_dir, new_filename)

        # Move the file using the centralized FileSystemManager
        FileSystemManager.move_file(file_path, dest_path)
        return dest_path


class ChecksumBatchStrategy(BatchStrategy):
    """
    A batch strategy for calculating checksums of files.
    """
    def __init__(self, directory: str, algorithm: str = 'sha256', **kwargs):
        super().__init__(**kwargs)
        self.directory = normalize_path(directory)
        self.algorithm = algorithm

    def execute(self, file_path: str) -> Optional[str]:
        """Calculates the checksum and returns it as a formatted string."""
        from core.filesystem import FileSystemManager

        # Store relative path as key
        filename = os.path.relpath(file_path, self.directory)
        checksum = FileSystemManager.calculate_hash(file_path, self.algorithm)
        if checksum:
            return f'{filename}: {checksum}'
        return None


class RemoveEmptyDirsStrategy(BatchStrategy):
    """
    A batch strategy for removing all empty subdirectories within a directory.
    This strategy overrides the default 'run' method to iterate over directories
    instead of files.
    """
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.removed_dirs = []

    def execute(self, dir_path: str) -> Optional[str]:
        """Removes a directory if it is empty."""
        try:
            if not os.listdir(dir_path):
                os.rmdir(dir_path)
                self.removed_dirs.append(dir_path)
                return dir_path
        except OSError as e:
            logging.warning("Could not remove directory %s: %s", dir_path, e)
        return None

    def run(self, directory: str, **kwargs) -> List[str]:
        """Overrides the default run method to iterate over directories."""
        directory = normalize_path(directory)
        for dirpath, dirs, _ in os.walk(directory, topdown=False):
            for d in dirs:
                full_path = os.path.join(dirpath, d)
                self.execute(full_path)
        return self.removed_dirs


# --- In-Memory Data Processing Pipeline ---

# ⚛️ Catalyst: Generalization using the Data Processing Pipeline Pattern.
# The framework below defines a configurable pipeline for processing in-memory
# data (e.g., a Pillow image object). Instead of a monolithic function with
# hardcoded steps, this pattern allows a sequence of "processors" to be
# dynamically composed into a workflow. This makes the logic more modular,
# reusable, and easier to test.
#
# Principles applied:
# - Composition: The `DataProcessingPipeline` composes multiple `Processor`
#   objects into a single, executable workflow.
# - Strategy Pattern: Each `Processor` is a self-contained strategy for
#   a specific transformation (e.g., scaling, cropping).
# - Declarative Abstraction: A complex image manipulation task is declared as a
#   list of processors, separating the "what" from the "how."

class Processor(ABC):
    """
    Abstract base class for a single step in a data processing pipeline.
    This defines the common interface for all data processing operations.
    """
    @abstractmethod
    def process(self, data: Any) -> Any:
        """
        Processes data and returns the modified data.

        Args:
            data: The data to process (e.g., a Pillow Image, a string, etc.).

        Returns:
            The processed data.
        """
        pass

class DataProcessingPipeline:
    """
    Executes a data processing workflow on an in-memory object.
    This engine takes data and applies a series of processor steps to it.
    """
    @staticmethod
    def run(data: Any, processors: List[Processor]) -> Any:
        """
        Runs the data through the configured processing pipeline.

        Args:
            data: The initial data object.
            processors: A list of objects that implement the Processor interface.

        Returns:
            The final data object after all processing steps.
        """
        if not processors:
            return data

        processed_data = data
        for processor in processors:
            if not isinstance(processor, Processor):
                raise TypeError("All processors must be instances of Processor.")
            processed_data = processor.process(processed_data)

        return processed_data


class SubfolderFileTransferStrategy(CopyBatchStrategy):
    """
    Batch strategy to copy a specific file from each sub-folder of a directory
    to a destination directory, renaming the copied file with a counter.
    """
    def __init__(self, dst_dir: str, filename: str, **kwargs):
        super().__init__(dst_dir, **kwargs)
        self.filename = filename
        self.counter = 1

    def execute(self, dir_path: str) -> Optional[str]:
        """
        Copies the specified file from the subdirectory to the destination.
        """
        from core.filesystem import FileSystemManager

        src_path = os.path.join(dir_path, self.filename)
        if os.path.exists(src_path):
            _, file_extension = os.path.splitext(self.filename)
            dst_path = os.path.join(self.dst_dir, str(self.counter) + file_extension)
            FileSystemManager.copy_file(src_path, dst_path)
            self.counter += 1
            return dst_path
        return None

    def run(self, directory: str, **kwargs) -> List[str]:
        """Overrides the default run to iterate over directories."""
        results = []
        sorted_entries = sorted(os.scandir(directory), key=lambda e: e.name)
        for entry in sorted_entries:
            if entry.is_dir():
                try:
                    result = self.execute(entry.path)
                    if result:
                        results.append(result)
                except Exception as e:
                    logging.error("Error processing directory %s: %s", entry.path, e)
        return results


class CounterBasedRenameStrategy(BatchStrategy):
    """
    A batch strategy for renaming files with a specified prefix, a counter,
    and an optional suffix.
    """
    def __init__(self, prefix: str, suffix: str = '', **kwargs):
        super().__init__(**kwargs)
        self.prefix = prefix
        self.suffix = suffix
        self.counter = 1

    def execute(self, file_path: str) -> Optional[str]:
        """Renames a single file with the configured prefix, counter, and suffix."""
        from core.filesystem import FileSystemManager

        dirpath = os.path.dirname(file_path)
        _, file_extension = os.path.splitext(file_path)

        if self.suffix:
            new_filename = f"{self.prefix}{self.counter}{self.suffix}"
        else:
            new_filename = f"{self.prefix}{self.counter}{file_extension}"

        new_path = os.path.join(dirpath, new_filename)
        FileSystemManager.rename_file(
            file_path, new_path,
            self.options.get('directory'),
            on_conflict=self.options.get('on_conflict', 'number_suffix')
        )
        self.counter += 1
        return new_path


class SplitAndRenameStrategy(BatchStrategy):
    """
    A batch strategy for renaming files by removing the content after the
    first underscore in the filename.
    """
    def execute(self, file_path: str) -> Optional[str]:
        """Renames a single file by splitting its name at the first '_'."""
        from core.filesystem import FileSystemManager

        dirpath = os.path.dirname(file_path)
        filename = os.path.basename(file_path)
        filename_no_ext, file_extension = os.path.splitext(filename)

        parts = filename_no_ext.split('_', 1)
        if len(parts) > 1:
            new_filename = parts[0] + file_extension
            new_path = os.path.join(dirpath, new_filename)
            FileSystemManager.rename_file(
                file_path, new_path,
                self.options.get('directory'),
                on_conflict=self.options.get('on_conflict', 'number_suffix')
            )
            return new_path
        return None

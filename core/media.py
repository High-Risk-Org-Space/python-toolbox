"""Centralized media operations for conversion and trimming.

This module provides a unified interface for all media processing operations,
including video/audio/image conversion and media trimming. All media operations
should go through the MediaProcessor class.
"""
import os
import shutil
import subprocess
import logging
import inspect
import time
import ffmpeg
from multiprocessing import Process, Queue
from typing import Optional, Dict, Any, Iterable, List
from abc import ABC, abstractmethod
from core.patterns import run_batch_operation, CallableBatchStrategy, BatchStrategy, DataProcessingPipeline, Processor
from utils.path_utils import normalize_path, iter_files


class MediaProcessingError(Exception):
    """Custom exception for media processing failures."""
    pass


def _check_command_exists(command: str):
    """
    Verifies that a command-line tool is installed and accessible.

    Args:
        command: The name of the command to check (e.g., "ffmpeg").

    Raises:
        FileNotFoundError: If the command is not found in the system's PATH.
    """
    if not shutil.which(command):
        raise FileNotFoundError(
            f"'{command}' is not installed or not in your PATH. "
            "Please install it to use this feature."
        )

def _run_command(cmd: list[str], input_path: str, tool_name: str, timeout: Optional[int] = 60):
    """
    Executes a command-line tool with standardized error handling.

    Args:
        cmd: The command and its arguments as a list of strings.
        input_path: The path to the input file, used for logging.
        tool_name: The name of the tool being executed, used for logging.
        timeout: The timeout for the command in seconds. `None` for no timeout.

    Raises:
        MediaProcessingError: If the command fails.
    """
    # 📡 Trace: Use structured logging for external command execution.
    # This provides a critical audit trail with tool-specific context,
    # enabling better filtering and analysis in production logs.
    logging.info(
        f"Executing {tool_name} command for '{input_path}'.",
        extra={'props': {
            'tool': tool_name,
            'input': input_path,
            'command': " ".join(cmd)
        }}
    )
    start_time = time.perf_counter()
    try:
        # 🛡️ Aegis: Add a configurable timeout to prevent hangs.
        # The timeout is now passed as an argument, allowing different values
        # for different operations (e.g., a longer timeout for video conversion).
        # A value of `None` means no timeout.
        #
        # 🛡️ Aegis: Use errors='replace' to handle non-UTF-8 output.
        # External tools like ffmpeg can sometimes produce output with
        # non-standard encodings. Using errors='replace' prevents a
        # UnicodeDecodeError from crashing the command execution before
        # we can even process the actual failure or timeout.
        subprocess.run(
            cmd, check=True, capture_output=True, text=True,
            timeout=timeout, errors='replace'
        )
        # 📡 Trace: Log the successful completion of the external command with duration.
        duration = time.perf_counter() - start_time
        logging.info(
            f"{tool_name} command completed successfully in {round(duration, 2)}s.",
            extra={'props': {
                'tool': tool_name,
                'input': input_path,
                'duration_seconds': round(duration, 4)
            }}
        )
    except FileNotFoundError:
        # 🛡️ Aegis: Harden against missing executable files
        # 📡 Trace: Standardize logging with structured context.
        logging.error(
            f"Command '{cmd[0]}' not found or not executable.",
            extra={'props': {
                'tool': tool_name,
                'input': input_path,
                'command': " ".join(cmd)
            }}
        )
        raise MediaProcessingError(f"Could not execute '{cmd[0]}'. Please ensure it is correctly installed and configured.")
    except PermissionError:
        # 🛡️ Aegis: Harden against executable permission errors
        # 📡 Trace: Standardize logging with structured context.
        logging.error(
            f"Permission denied to execute command: {cmd[0]}",
            extra={'props': {
                'tool': tool_name,
                'input': input_path,
                'command': " ".join(cmd)
            }}
        )
        raise MediaProcessingError(f"Permission denied to execute '{cmd[0]}'. Please check file permissions.")
    except subprocess.TimeoutExpired as e:
        duration = time.perf_counter() - start_time
        # 📡 Trace: Include structured context and duration in timeout errors.
        logging.error(
            f"{tool_name} command timed out after {round(duration, 2)}s.",
            extra={'props': {
                'tool': tool_name,
                'input': input_path,
                'command': " ".join(cmd),
                'timeout': timeout,
                'duration_seconds': round(duration, 4),
                'stdout': e.stdout,
                'stderr': e.stderr
            }}
        )
        raise MediaProcessingError(f"{tool_name} timed out for {input_path}") from e
    except subprocess.CalledProcessError as e:
        duration = time.perf_counter() - start_time
        # 📡 Trace: Include structured context and duration in execution failures.
        logging.error(
            f"{tool_name} command failed after {round(duration, 2)}s.",
            extra={'props': {
                'tool': tool_name,
                'input': input_path,
                'command': " ".join(cmd),
                'exit_code': e.returncode,
                'duration_seconds': round(duration, 4),
                'stdout': e.stdout,
                'stderr': e.stderr
            }}
        )
        raise MediaProcessingError(f"{tool_name} failed for {input_path}") from e


def optimize_png(file_path: str, iterations: int = 3, timeout: int = 60):
    """
    Losslessly compress a PNG file using optipng.

    This function attempts to optimize a PNG file multiple times. It uses
    the internal `_run_command` utility for robust execution and logging.
    """
    # optipng is an optional tool. We check if it exists before trying to run it.
    if not shutil.which('optipng'):
        logging.warning(f"optipng is not installed. Skipping advanced optimization for {file_path}.")
        return

    for i in range(iterations):
        try:
            cmd = ['optipng', '-o7', file_path]
            _run_command(cmd, file_path, "optipng", timeout=timeout)
        except MediaProcessingError as e:
            # We log a warning instead of failing the whole batch, as
            # optimization is an optional enhancement.
            logging.warning(f"Optipng optimization iteration {i+1} failed for {file_path}: {e}")
            break


def _check_pil_installed():
    """Checks if the Pillow library is installed."""
    try:
        from PIL import Image
    except ImportError:
        raise ImportError(
            "The 'Pillow' library is required for this image format, but it is not installed. "
            "Please install it by running: pip install Pillow"
        )


# ⚛️ Catalyst: Generalization using the Strategy Pattern for Media Conversion
# The classes below define a framework for converting media files. Instead of
# monolithic methods, this pattern uses interchangeable "strategy" objects,
# each responsible for a specific conversion tool (e.g., FFmpeg, Pillow). This
# makes the system more flexible, extensible, and easier to maintain.

# ⚛️ Catalyst: Generalization using the Strategy Pattern for all Media Operations.
# The classes below define a unified framework for all media processing tasks.
# Instead of separate hierarchies for different operations (e.g., conversion,
# trimming), this pattern uses a single, abstract `MediaOperationStrategy`.
# This makes the system more cohesive, extensible, and easier to maintain.

class MediaOperationStrategy(ABC):
    """Abstract base class for all media processing strategies.

    This defines the common interface, ensuring that any media operation context
    (like a converter or trimmer) can use any concrete strategy interchangeably.
    """
    @abstractmethod
    def execute(self, input_path: str, output_path: str, **kwargs) -> Optional[str]:
        """
        Executes the media processing strategy.

        Args:
            input_path: Path to the source media file.
            output_path: Path to the destination media file.
            **kwargs: Additional options specific to the strategy (e.g., codec, quality).

        Returns:
            The path to the converted output file.
        """
        pass


class FFmpegStrategy(MediaOperationStrategy):
    """A unified strategy for all FFmpeg-based operations."""
    def __init__(self):
        _check_command_exists("ffmpeg")

    def execute(self, input_path: str, output_path: str, **kwargs) -> str:
        timeout = kwargs.pop('timeout', 60)
        cmd = ['ffmpeg', '-y', '-i', input_path]

        # Video/Audio Conversion
        # Use appropriate flags based on conversion type or operation
        conversion_type = kwargs.get('conversion_type')
        operation_type = kwargs.get('operation_type')

        if kwargs.get('codec'):
            # If explicitly audio conversion, use -c:a.
            # Otherwise (video or trim), default to -c:v.
            if conversion_type == 'audio':
                cmd.extend(['-c:a', kwargs['codec']])
            else:
                cmd.extend(['-c:v', kwargs['codec']])

        if kwargs.get('bitrate'):
            # If explicitly video conversion, use -b:v.
            # Otherwise (audio or trim), default to -b:a to preserve backward compatibility.
            if conversion_type == 'video':
                cmd.extend(['-b:v', kwargs['bitrate']])
            else:
                cmd.extend(['-b:a', kwargs['bitrate']])

        # Trimming
        start = kwargs.get('start')
        end = kwargs.get('end')
        if start is not None and end is not None:
            if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                raise ValueError("Start and end times must be numeric values (seconds).")
            if start < 0 or end < 0:
                raise ValueError("Start and end times cannot be negative.")
            if end != 0 and start >= end:
                raise ValueError("Start time must be less than end time.")

            cmd.extend(['-ss', str(start)])
            if end != 0:
                cmd.extend(['-to', str(end)])

            # Use stream copy for trimming unless a codec is specified
            if not kwargs.get('codec'):
                cmd.extend(['-c', 'copy'])

        if kwargs.get('remove_metadata'):
            cmd.extend(['-map_metadata', '-1'])

        cmd.append(output_path)
        _run_command(cmd, input_path, "ffmpeg", timeout=timeout)
        return output_path




class CWebpStrategy(MediaOperationStrategy):
    """Conversion strategy for images to WEBP using cwebp."""
    def __init__(self):
        # BUG: Check for cwebp dependency on initialization.
        # This ensures the application fails fast if the tool is not installed.
        _check_command_exists("cwebp")

    def execute(self, input_path: str, output_path: str, **kwargs) -> str:
        quality = kwargs.get('quality', 80)
        timeout = kwargs.pop('timeout', 60)

        # 🛡️ Aegis: Add robust validation for image quality
        # This prevents a crash in the external `cwebp` tool if the user provides
        # an invalid (non-integer or out-of-range) quality value. By
        # validating upfront, we fail fast with a clear error message.
        if not isinstance(quality, int) or not (0 <= quality <= 100):
            raise ValueError("Image quality for WebP must be an integer between 0 and 100.")

        cmd = ['cwebp', '-q', str(quality), input_path, '-o', output_path]
        _run_command(cmd, input_path, "cwebp", timeout=timeout)
        return output_path


def pillow_convert_process(queue, input_path, output_path, **kwargs):
    try:
        from PIL import Image
        quality = kwargs.get('quality', 80)
        if not isinstance(quality, int) or not (1 <= quality <= 100):
            raise ValueError("Image quality must be an integer between 1 and 100.")
        Image.open(input_path).save(output_path, quality=quality)
        queue.put(None)
    except Exception as e:
        queue.put(e)

def lrc_to_vtt_process(queue, input_path, output_path, **kwargs):
    try:
        with open(input_path, 'r', encoding='utf-8') as lrc:
            with open(output_path, 'w', encoding='utf-8') as vtt:
                vtt.write("WEBVTT\n\n")
                for line in lrc:
                    vtt.write(line)
        queue.put(None)
    except Exception as e:
        queue.put(e)

class PillowStrategy(MediaOperationStrategy):
    """Conversion strategy for images using the Pillow library."""

    def __init__(self):
        _check_pil_installed()

    def execute(self, input_path: str, output_path: str, **kwargs) -> str:
        timeout = kwargs.get('timeout', 60)
        queue = Queue()

        process = Process(target=pillow_convert_process, args=(queue, input_path, output_path), kwargs=kwargs)
        process.start()
        process.join(timeout=timeout)

        if process.is_alive():
            process.terminate()
            process.join()
            logging.error("Pillow conversion timed out for %s", input_path)
            raise MediaProcessingError(f"Image conversion timed out for {input_path}")

        exception = queue.get()
        if exception:
            if isinstance(exception, ValueError):
                log_msg = "Invalid quality value for Pillow conversion of %s: %s"
                exc_msg = f"Invalid quality setting for {input_path}"
            elif isinstance(exception, IOError):
                log_msg = "Pillow failed due to a file error for %s: %s"
                exc_msg = f"Image conversion failed for {input_path} due to a file error."
            else:
                log_msg = "Pillow failed during image conversion for %s: %s"
                exc_msg = f"Image conversion failed for {input_path}"
            logging.error(log_msg, input_path, exception)
            raise MediaProcessingError(exc_msg) from exception

        return output_path


class LrcToVttStrategy(MediaOperationStrategy):
    """Conversion strategy for LRC subtitle files to VTT format."""
    def execute(self, input_path: str, output_path: str, **kwargs) -> str:
        timeout = kwargs.get('timeout', 60)
        queue = Queue()

        process = Process(target=lrc_to_vtt_process, args=(queue, input_path, output_path), kwargs=kwargs)
        process.start()
        process.join(timeout=timeout)

        if process.is_alive():
            process.terminate()
            process.join()
            logging.error("LRC to VTT conversion timed out for %s", input_path)
            raise MediaProcessingError(f"Subtitle conversion timed out for {input_path}")

        exception = queue.get()
        if exception:
            if isinstance(exception, UnicodeDecodeError):
                log_msg = "Encoding error during LRC to VTT conversion for %s. The file is not valid UTF-8. Error: %s"
                exc_msg = f"Subtitle conversion failed for {input_path} due to an encoding error."
            elif isinstance(exception, OSError):
                log_msg = "File operation error during LRC to VTT conversion for %s: %s"
                exc_msg = f"Subtitle conversion failed for {input_path}"
            else:
                log_msg = "LRC to VTT conversion failed for %s: %s"
                exc_msg = f"Subtitle conversion failed for {input_path}"
            logging.error(log_msg, input_path, exception)
            raise MediaProcessingError(exc_msg) from exception

        return output_path


class MediaOperationStrategyFactory:
    """A factory for creating media processing strategies.

    This class centralizes the logic for selecting and instantiating the correct
    strategy based on the operation type (e.g., convert, trim) and other
    parameters. This decouples the MediaProcessor from the concrete strategy
    implementations, making the system more extensible and easier to maintain.
    """
    @staticmethod
    def create_strategy(operation_type: str, **kwargs) -> MediaOperationStrategy:
        """Creates and returns a media operation strategy instance."""
        # 🛡️ Aegis: Harden against missing external dependencies.
        # This `try...except` block catches `FileNotFoundError` which is raised
        # during a strategy's initialization if a required command-line tool
        # (like ffmpeg or cwebp) is not installed. By catching this and
        # re-raising it as a `MediaProcessingError`, we prevent an unhandled
        # exception from crashing the GUI and provide a more informative,
        # catchable error for the application to handle gracefully.
        try:
            if operation_type == 'convert':
                conversion_type = kwargs.get('conversion_type')
                output_format = kwargs.get('output_format')
                input_path = kwargs.get('input_path')

                if conversion_type in ('video', 'audio'):
                    return FFmpegStrategy()
                elif conversion_type == 'image':
                    if output_format == 'webp':
                        return CWebpStrategy()
                    return PillowStrategy()
                elif conversion_type == 'subtitle':
                    if input_path.lower().endswith('.lrc') and output_format == 'vtt':
                        return LrcToVttStrategy()
                    else:
                        raise NotImplementedError(
                            f"Subtitle conversion from '{os.path.basename(input_path)}' to "
                            f"'{output_format}' is not supported."
                        )
                else:
                    raise ValueError(f"Unknown conversion type: {conversion_type}")
            elif operation_type == 'trim':
                return FFmpegStrategy()
            else:
                raise ValueError(f"Unknown operation type: {operation_type}")
        except FileNotFoundError as e:
            # Re-raise as a more specific, application-level exception
            raise MediaProcessingError(str(e)) from e




class MediaProcessor:
    """Unified media processing for conversion and trimming.
    
    This class provides static methods for all media operations:
    - Video conversion (format changes, codec selection)
    - Audio conversion (format changes, bitrate control)
    - Image conversion (format changes, quality control)
    - Subtitle conversion (LRC to VTT)
    - Media trimming (start/end times, metadata removal)
    - Batch processing for all operations
    """
    
    # Supported file extensions for each media type
    MEDIA_EXTENSIONS = {
        'video': ('.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv'),
        'audio': ('.mp3', '.wav', '.ogg', '.flac', '.aac', '.m4a'),
        'image': ('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'),
        'subtitle': ('.lrc', '.srt', '.vtt', '.ass')
    }

    @staticmethod
    def _get_media_info(input_path: str) -> Dict[str, Any]:
        """Safely get media file information using ffprobe."""
        # 🛡️ Aegis: Harden against non-media files to prevent crashes.
        # This check prevents `ffmpeg.probe` from being called on unsupported
        # file types (like .txt or .srt), which could cause a crash and halt a
        # batch operation. By validating the extension first, we ensure that
        # only media files are probed, making the system more resilient.
        file_ext = os.path.splitext(input_path)[1].lower()
        allowed_extensions = (
            MediaProcessor.MEDIA_EXTENSIONS['video'] +
            MediaProcessor.MEDIA_EXTENSIONS['audio']
        )
        if file_ext not in allowed_extensions:
            return {}

        # 🐞 Glitch: Normalize path *before* try/except block to ensure it's
        # available for logging in the case of an error.
        normalized_input_path = normalize_path(input_path)
        try:
            return ffmpeg.probe(normalized_input_path)
        except (ffmpeg.Error, IOError) as e:
            # 🐞 Glitch: The original code logged the raw exception object for IOError.
            # This fix ensures that a clear string representation is always logged,
            # improving debuggability.
            error_message = e.stderr.decode('utf-8', errors='ignore') if hasattr(e, 'stderr') else str(e)
            logging.error(
                "ffprobe failed for %s. Error: %s",
                normalized_input_path, error_message
            )
            return {}

    @staticmethod
    def _execute_operation(
        operation_type: str,
        input_path: str,
        output_path: str,
        **kwargs
    ) -> Optional[str]:
        """A generic, private method to execute any media operation."""
        input_path = normalize_path(input_path)
        output_path = normalize_path(output_path)

        # 🐞 Glitch: Add conflict resolution to prevent accidental overwrites.
        # Media operations should follow the same safety patterns as file
        # operations. By resolving conflicts before execution, we ensure that
        # conversion and trimming do not silently overwrite existing files.
        from core.filesystem import FileNamingManager
        on_conflict = kwargs.get('on_conflict', 'number_suffix')
        final_output_path = FileNamingManager.resolve_conflict(output_path, on_conflict)

        strategy = MediaOperationStrategyFactory.create_strategy(
            operation_type, **{'input_path': input_path, **kwargs}
        )

        # Ensure operation_type is available to the strategy's execute method
        all_kwargs = {'operation_type': operation_type, **kwargs}

        # We can use a generic context class or execute directly
        return strategy.execute(input_path, final_output_path, **all_kwargs)

    @staticmethod
    def _execute_conversion(
        conversion_type: str,
        input_path: str,
        output_format: str,
        **kwargs
    ) -> str:
        """A generic, private method to execute any conversion."""
        output_path = os.path.splitext(normalize_path(input_path))[0] + f'.{output_format}'

        operation_kwargs = {
            'conversion_type': conversion_type,
            'output_format': output_format,
            **kwargs
        }

        result = MediaProcessor._execute_operation(
            'convert', input_path, output_path, **operation_kwargs
        )

        if result is None:
            # This should be unreachable for conversion operations, which always return a path
            raise MediaProcessingError(
                f"Conversion operation for {input_path} unexpectedly returned None."
            )
        return result

    @staticmethod
    def convert_video(input_path: str, output_format: str = 'mp4', timeout: Optional[int] = 60, **kwargs) -> str:
        """Convert video to specified format using the Strategy Pattern.
        
        Args:
            input_path: Path to input video file.
            output_format: Output format (mp4, avi, mkv, etc.).
            timeout: Timeout in seconds for the conversion process.
            **kwargs: Additional options (codec, bitrate, etc.).
        
        Returns:
            Path to output file.
        """
        all_kwargs = {'timeout': timeout, **kwargs}
        return MediaProcessor._execute_conversion(
            'video', input_path, output_format, **all_kwargs
        )

    @staticmethod
    def convert_audio(input_path: str, output_format: str = 'wav', timeout: Optional[int] = 60, **kwargs) -> str:
        """Convert audio to specified format using the Strategy Pattern.
        
        Args:
            input_path: Path to input audio file.
            output_format: Output format (wav, mp3, ogg, etc.).
            timeout: Timeout in seconds for the conversion process.
            **kwargs: Additional options (bitrate, etc.).
        
        Returns:
            Path to output file.
        """
        all_kwargs = {'timeout': timeout, **kwargs}
        return MediaProcessor._execute_conversion(
            'audio', input_path, output_format, **all_kwargs
        )

    @staticmethod
    def convert_image(input_path: str, output_format: str = 'webp', quality: int = 80, timeout: Optional[int] = 60, **kwargs) -> str:
        """Convert image to specified format using the Strategy Pattern.
        
        Args:
            input_path: Path to input image file.
            output_format: Output format (webp, jpg, png, etc.).
            quality: Quality setting for lossy formats (0-100).
            timeout: Timeout in seconds for the conversion process.
            **kwargs: Additional options.
        
        Returns:
            Path to output file.
        """
        all_kwargs = {'quality': quality, 'timeout': timeout, **kwargs}
        return MediaProcessor._execute_conversion(
            'image', input_path, output_format, **all_kwargs
        )

    @staticmethod
    def convert_subtitle(input_path: str, output_format: str = 'vtt', **kwargs) -> str:
        """Convert subtitle to specified format using the Strategy Pattern.

        Args:
            input_path: Path to input subtitle file.
            output_format: Output format (e.g., 'vtt').
            **kwargs: Additional options.

        Returns:
            Path to the output file.
        """
        return MediaProcessor._execute_conversion(
            'subtitle', input_path, output_format, **kwargs
        )
    
    @staticmethod
    def trim_media(input_path: str, output_path: str, start: float, end: float, 
                   remove_metadata: bool = False, timeout: Optional[int] = 60) -> None:
        """Trim media file to specified time range using the Strategy Pattern.
        
        Args:
            input_path: Path to input media file.
            output_path: Path to output file.
            start: Start time in seconds.
            end: End time in seconds.
            remove_metadata: Whether to remove metadata from output.
            timeout: Timeout in seconds for the trimming process.
        """
        operation_kwargs = {
            'start': start,
            'end': end,
            'remove_metadata': remove_metadata,
            'timeout': timeout
        }

        MediaProcessor._execute_operation(
            'trim', input_path, output_path, **operation_kwargs
        )
    
    @staticmethod
    def batch_convert(directory: str, conversion_type: str, recursive: bool = False, timeout: Optional[int] = None, **kwargs) -> list:
        """Batch convert media files using the declarative CallableBatchStrategy.

        Args:
            directory: Directory containing files to convert.
            conversion_type: Type of conversion ('video', 'audio', 'image', 'subtitle').
            recursive: Whether to include subdirectories.
            timeout: Timeout for each file conversion. Defaults to None (no timeout).
            **kwargs: Additional options passed to converter (output_format, quality, etc.).

        Returns:
            List of output file paths.
        """
        # ⚛️ Catalyst: Generalization using the CallableBatchStrategy.
        # This refactoring replaces the specific `ConversionBatchStrategy` with the
        # highly reusable `CallableBatchStrategy`. The logic for selecting the
        # correct operation and extensions is now cleanly handled here, while the
        # core batch processing is delegated to the generic framework. This
        # improves maintainability and extensibility.
        valid_args_map = {
            'video': {'output_format', 'codec', 'bitrate', 'remove_original', 'remove_metadata'},
            'audio': {'output_format', 'codec', 'bitrate', 'remove_original', 'remove_metadata'},
            'image': {'output_format', 'quality', 'remove_original'},
            'subtitle': {'output_format', 'remove_original'}
        }
        valid_args = valid_args_map.get(conversion_type)
        if valid_args is None:
            raise ValueError(f"Unknown conversion type: '{conversion_type}'")

        unknown_args = set(kwargs.keys()) - valid_args
        if unknown_args:
            raise ValueError(
                f"Unknown arguments for '{conversion_type}' conversion: {', '.join(unknown_args)}. "
                f"Valid arguments are: {', '.join(valid_args)}"
            )

        # 1. Select the appropriate conversion function and file extensions
        operation_map = {
            'video': (MediaProcessor.convert_video, MediaProcessor.MEDIA_EXTENSIONS['video']),
            'audio': (MediaProcessor.convert_audio, MediaProcessor.MEDIA_EXTENSIONS['audio']),
            'image': (MediaProcessor.convert_image, MediaProcessor.MEDIA_EXTENSIONS['image']),
            'subtitle': (MediaProcessor.convert_subtitle, MediaProcessor.MEDIA_EXTENSIONS['subtitle']),
        }

        operation, extensions = operation_map.get(conversion_type, (None, None))

        if not operation:
            raise ValueError(f"Unknown conversion type: {conversion_type}")

        # 2. Prepare the arguments for the strategy
        all_kwargs = {'timeout': timeout, **kwargs}
        if 'remove_original' in all_kwargs:
            # The remove_original logic is now handled by the strategy's execute method
            # so we don't pass it to the conversion function.
            pass

        # 3. Create and run the generic strategy
        def on_success(input_path, output_path):
            if kwargs.get('remove_original'):
                # 🐞 Glitch: Use the centralized FileSystemManager for safer
                # removal and ensure we don't delete the file if input and
                # output paths are the same (which can happen with some formats).
                from core.filesystem import FileSystemManager
                if normalize_path(input_path) != normalize_path(output_path):
                    FileSystemManager.remove_file(input_path)

        strategy = CallableBatchStrategy(
            operation=operation,
            extensions=extensions,
            on_success=on_success,
            **all_kwargs
        )

        # 🐞 Glitch: Add a filter to prevent redundant conversions.
        # If the output format is the same as the input file's extension,
        # we skip the conversion to avoid redundant work and potential
        # issues with same-format re-encoding.
        target_format = kwargs.get('output_format')
        if not target_format:
            # Pick default based on conversion type if not specified
            defaults = {'video': 'mp4', 'audio': 'wav', 'image': 'webp', 'subtitle': 'vtt'}
            target_format = defaults.get(conversion_type)

        if target_format:
            target_ext = f".{target_format.lower()}"
            def conversion_filter(file_path: str) -> bool:
                return not file_path.lower().endswith(target_ext)

            strategy.filter = conversion_filter

        return run_batch_operation(directory, strategy, recursive=recursive)
    
    @staticmethod
    def batch_trim(directory: str, start: float, end: float,
                   remove_metadata: bool = False, recursive: bool = False, timeout: Optional[int] = None) -> list:
        """Batch trim media files using the declarative CallableBatchStrategy.

        Args:
            directory: Directory containing files to trim.
            start: Start time in seconds.
            end: End time in seconds.
            remove_metadata: Whether to remove metadata from output.
            recursive: Whether to include subdirectories.
            timeout: Timeout for each file trim. Defaults to None (no timeout).

        Returns:
            List of output file paths.
        """
        # ⚛️ Catalyst: Generalization using the CallableBatchStrategy.
        # This refactoring replaces the specific `TrimmingBatchStrategy` with the
        # reusable `CallableBatchStrategy`. This simplifies the `MediaProcessor`
        # by removing bespoke batch classes and makes the overall framework
        # more consistent and maintainable.

        output_dir = os.path.join(normalize_path(directory), "trimmed")
        os.makedirs(output_dir, exist_ok=True)

        def trim_operation(input_path: str, **kwargs) -> str:
            """A wrapper to adapt trim_media to the batch operation signature."""
            filename = os.path.basename(input_path)
            output_path = os.path.join(output_dir, filename)

            # Extract only the valid arguments for trim_media
            trim_args = {
                'start': start,
                'end': end,
                'remove_metadata': remove_metadata,
                'timeout': timeout
            }

            MediaProcessor.trim_media(input_path, output_path, **trim_args)
            return output_path

        strategy = CallableBatchStrategy(
            operation=trim_operation,
            extensions=MediaProcessor.MEDIA_EXTENSIONS['video'] + MediaProcessor.MEDIA_EXTENSIONS['audio'],
            # Pass arguments for the wrapper
            start=start,
            end=end,
            remove_metadata=remove_metadata,
            timeout=timeout
        )

        # 🐞 Glitch: Add a filter to prevent the batch operation from processing
        # its own output directory. Without this, a recursive batch trim would
        # find and re-process files in the 'trimmed' folder, leading to
        # redundant work and potential naming conflicts.
        def trim_filter(file_path: str) -> bool:
            normalized_path_str = normalize_path(file_path)
            # Skip if the file is inside the output directory
            return not normalized_path_str.startswith(os.path.join(output_dir, ""))

        strategy.filter = trim_filter

        return run_batch_operation(directory, strategy, recursive=recursive)


# ⚛️ Catalyst: Image Processing Pipeline Components
# The classes below are concrete implementations of the `ImageProcessor`
# strategy. Each class encapsulates a single, specific image transformation,
# allowing them to be composed into a flexible data processing pipeline using
# the `DataProcessingPipeline` engine. This modular approach makes the image
# processing logic more reusable, testable, and maintainable.

from core.patterns import Processor
from PIL import Image

class ImageScaler(Processor):
    """
    A pipeline step to scale an image so its shorter edge matches a target size.
    """
    def __init__(self, size: int):
        # 🛡️ Aegis: Validate that the target size is a positive integer.
        # This prevents logic errors or crashes in Pillow if an invalid size
        # (e.g., 0, negative, or non-integer) is provided during initialization.
        if not isinstance(size, int) or size <= 0:
            raise ValueError(f"Target size must be a positive integer, got: {size}")
        self.size = size

    def process(self, data: Image.Image) -> Image.Image:
        """
        Scales the image, maintaining aspect ratio.
        """
        width, height = data.size

        # 🛡️ Aegis: Harden against images with zero width or height.
        # While rare, a zero-dimension image (which can result from file corruption)
        # would cause a ZeroDivisionError when calculating the scaling factor.
        # By checking upfront, we fail fast with a clear error message.
        if width == 0 or height == 0:
            raise ValueError(f"Cannot scale an image with zero dimensions: {width}x{height}")

        if width < height:
            new_width = self.size
            new_height = int((self.size / width) * height)
        else:
            new_height = self.size
            new_width = int((self.size / height) * width)

        return data.resize((new_width, new_height), Image.LANCZOS)

class ImageCenterCropper(Processor):
    """
    A pipeline step to crop an image to a square from its center.
    """
    def __init__(self, size: int):
        # 🛡️ Aegis: Validate that the target size is a positive integer.
        # This prevents logic errors or crashes in Pillow if an invalid size
        # (e.g., 0, negative, or non-integer) is provided during initialization.
        if not isinstance(size, int) or size <= 0:
            raise ValueError(f"Target size must be a positive integer, got: {size}")
        self.size = size

    def process(self, data: Image.Image) -> Image.Image:
        """
        Performs a center crop on the image.
        """
        width, height = data.size
        left = (width - self.size) // 2
        top = (height - self.size) // 2
        right = left + self.size
        bottom = top + self.size

        return data.crop((left, top, right, bottom))


class ImageProcessingStrategy(BatchStrategy):
    """
    A batch strategy for complex image processing workflows.

    This strategy encapsulates the entire image processing lifecycle:
    - Loading the image and handling orientation (EXIF).
    - Normalizing the image mode (e.g., to RGB).
    - Applying a sequence of processors via the DataProcessingPipeline.
    - Saving the result to a destination, preserving directory structure.
    - Optional post-save optimization (e.g., using optipng).
    """
    def __init__(self, input_dir: str, output_dir: str, pipeline: List[Processor], optimize: bool = False, **kwargs):
        super().__init__(**kwargs)
        self.src_dir = normalize_path(input_dir)
        self.dst_dir = normalize_path(output_dir)
        self.pipeline = pipeline
        self.optimize = optimize

    def execute(self, file_path: str) -> Optional[str]:
        """Processes a single image file."""
        try:
            from PIL import Image, ImageOps
            with Image.open(file_path) as img:
                # 1. Pre-processing: handle orientation and color mode
                img = ImageOps.exif_transpose(img)
                if img.mode not in ("RGB", "RGBA"):
                    img = img.convert("RGB")

                # 2. Pipeline execution: apply transformations
                processed_img = DataProcessingPipeline.run(img, self.pipeline)

                # 3. Determine output path and ensure directory exists
                rel_path = os.path.relpath(file_path, self.src_dir)
                output_path = os.path.join(self.dst_dir, rel_path)
                # Force PNG format for consistency as in the original script
                output_path = os.path.splitext(output_path)[0] + ".png"
                os.makedirs(os.path.dirname(output_path), exist_ok=True)

                # 4. Save the image
                processed_img.save(output_path, "PNG", optimize=True)

                # 5. Optional post-processing optimization
                if self.optimize:
                    optimize_png(output_path)

                return output_path
        except Exception as e:
            logging.error(f"Failed to process image {file_path}: {e}")
            return None

    def get_extensions(self) -> Optional[Iterable[str]]:
        """Returns the supported image extensions."""
        return ('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp')

## 2024-05-20 - Unsafe Keyword Argument Forwarding

**Bug:** A `TypeError` occurred in a generic function that forwarded all its `**kwargs` to a variety of specific functions, one of which did not accept any keyword arguments.

**Root Cause:** The `MediaProcessor.batch_convert` function passed all of its `**kwargs` to the selected converter function. While this worked for most converters, `convert_lrc_to_vtt` accepts no keyword arguments, resulting in a `TypeError` when `batch_convert` was called with any extra parameters (e.g., `remove_original=True`).

**Prevention:** When creating generic dispatcher or factory functions that forward arguments, either ensure that all possible recipient functions have compatible signatures or add a layer of filtering to pass only the arguments that the specific recipient can accept. For this specific case, an `if` condition was added to handle the function with the incompatible signature. A more robust solution for a larger system might involve inspecting function signatures before calling them.
## 2024-05-24 - Hardcoded Stream Flags in Unified Strategy

**Bug:** FFmpeg commands were built using hardcoded video flags (e.g., `-c:v`) even for audio-only conversions, and audio flags (e.g., `-b:a`) for video bitrates.

**Root Cause:** The `FFmpegStrategy` was designed as a unified class for all media operations but lacked the logic to distinguish between video and audio streams when applying codec and bitrate flags. It assumed a "one size fits all" approach for these parameters.

**Prevention:** Unified strategies that wrap multi-purpose tools (like FFmpeg) must be context-aware. They should receive and inspect metadata about the current operation (e.g., `conversion_type` or `operation_type`) to select the appropriate tool-specific flags and parameters.

## 2026-02-16 - Output Directory Recursion in Batch Operations

**Bug:** In `MediaProcessor.batch_trim`, the process would enter an infinite loop or perform redundant work by scanning its own output directory (`trimmed/`) when the `recursive=True` flag was enabled.

**Root Cause:** The batch processing framework uses `os.walk` which, by default, descends into all subdirectories created during execution. Since `batch_trim` creates a `trimmed/` subdirectory within the input directory, it eventually finds and re-processes the files it just created.

**Prevention:** Batch operations that create new subdirectories within their input scope must explicitly filter out those output directories from their processing logic. Using a custom filter in the strategy to skip the known output path is an effective solution.

## 2026-02-16 - Accidental Deletion of Output during Post-Processing Cleanup

**Bug:** In `MediaProcessor.batch_convert`, if a file was converted to a format where the output path was identical to the input path (e.g., case-insensitive collisions or same-format conversion) and `remove_original=True` was set, the newly created output file would be deleted immediately after conversion.

**Root Cause:** The `on_success` callback lacked a safety check to ensure that the `input_path` being removed was not actually the same file as the `output_path` just generated.

**Prevention:** Post-processing cleanup logic that involves deleting source files must always verify that the source and destination paths are distinct, preferably by using normalized, absolute paths to account for symlinks and case-insensitive file systems.

"""Core components for building and executing automated workflows.

This module defines the data structures and engine for the Workflow Manager,
allowing users to create, save, and run multi-step processing pipelines.
"""
import logging
import time
import json
import os
import shutil
import tempfile
from core.media import MediaProcessor
from core.filesystem import FileSystemManager, FileNamingManager
from core.unlocker import FileUnlocker
from typing import List, Dict, Any
from abc import ABC, abstractmethod


# --- File-Based Workflow Engine ---

class WorkflowError(Exception):
    """Custom exception for workflow-related errors."""
    pass

class Workflow:
    """Manages a sequence of processing steps."""
    def __init__(self, name, output_dir=None):
        self.name = name
        self.steps = []
        self.output_dir = output_dir

    def to_dict(self):
        data = {"name": self.name, "steps": self.steps}
        if self.output_dir is not None:
            data["output_dir"] = self.output_dir
        return data

    def save(self, filepath):
        """Saves the workflow to a JSON file with error handling."""
        try:
            with open(filepath, 'w') as f:
                json.dump(self.to_dict(), f, indent=4)
        except IOError as e:
            raise WorkflowError(f"Failed to save workflow to {filepath}: {e}")

    @classmethod
    def from_dict(cls, data: Any) -> 'Workflow':
        """Creates a Workflow instance from a dictionary with validation."""
        if not isinstance(data, dict):
            raise WorkflowError("Invalid workflow data format: expected a dictionary.")

        if "name" not in data or "steps" not in data:
            raise WorkflowError("Invalid workflow data: missing 'name' or 'steps' keys.")

        output_dir = data.get("output_dir")
        if output_dir is not None and not isinstance(output_dir, str):
            raise WorkflowError("Invalid workflow data: 'output_dir' must be a string.")

        workflow = cls(data["name"], output_dir=output_dir)
        if not isinstance(data["steps"], list):
            raise WorkflowError("Invalid workflow data: 'steps' must be a list.")

        workflow.steps = data["steps"]
        return workflow

    @classmethod
    def load(cls, filepath: str) -> 'Workflow':
        """Loads a workflow from a JSON file with error handling and validation."""
        try:
            with open(filepath, 'r') as f:
                data = json.load(f)
            return cls.from_dict(data)
        except FileNotFoundError:
            raise WorkflowError(f"Workflow file not found: {filepath}")
        except json.JSONDecodeError as e:
            raise WorkflowError(f"Failed to parse workflow file {filepath}: Invalid JSON format. Error: {e}")
        except IOError as e:
            raise WorkflowError(f"Failed to read workflow file {filepath}: {e}")

class WorkflowEngine:
    """Executes a file-based workflow on a given set of files."""
    def __init__(self, workflow):
        self.workflow = workflow
        self.core_classes = {
            "MediaProcessor": MediaProcessor,
            "FileSystemManager": FileSystemManager,
            "FileNamingManager": FileNamingManager,
            "FileUnlocker": FileUnlocker,
        }

    def _export_outputs(self, source_path: str, output_path: str) -> None:
        """Copies final workflow outputs from the temporary workspace to output_path."""
        if not os.path.exists(source_path):
            logging.warning("Skipping export: workflow output path does not exist: %s", source_path)
            return

        if os.path.abspath(source_path) == os.path.abspath(output_path):
            return

        if os.path.isdir(source_path):
            os.makedirs(output_path, exist_ok=True)
            for item in os.listdir(source_path):
                s = os.path.join(source_path, item)
                d = os.path.join(output_path, item)
                if os.path.isdir(s):
                    shutil.copytree(s, d, symlinks=True, dirs_exist_ok=True)
                else:
                    shutil.copy2(s, d)
        elif os.path.isdir(output_path) or not os.path.splitext(output_path)[1]:
            os.makedirs(output_path, exist_ok=True)
            shutil.copy2(source_path, os.path.join(output_path, os.path.basename(source_path)))
        else:
            parent_dir = os.path.dirname(os.path.abspath(output_path))
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)
            shutil.copy2(source_path, output_path)

    def run(self, input_path, progress_callback=None, output_path=None):
        """Runs the workflow."""
        logging.info(
            "Workflow starting.",
            extra={'props': {'workflow_name': self.workflow.name, 'input_path': input_path}}
        )
        start_time = time.perf_counter()
        work_dir = tempfile.mkdtemp()
        try:
            if os.path.isdir(input_path):
                for item in os.listdir(input_path):
                    s = os.path.join(input_path, item)
                    # 🛡️ Aegis: Harden against corrupted video/audio files.
                    # Before processing, probe media files to ensure they are valid.
                    # If probing fails, log a warning and skip the file. This
                    # prevents the entire workflow from crashing on a single bad file.
                    # This check is limited to video/audio to avoid incorrectly
                    # filtering out text-based files like subtitles (.lrc).
                    if not os.path.isdir(s):
                        file_ext = os.path.splitext(item)[1].lower()
                        if file_ext in (MediaProcessor.MEDIA_EXTENSIONS['video'] +
                                        MediaProcessor.MEDIA_EXTENSIONS['audio']):
                            info = MediaProcessor._get_media_info(s)
                            if not info:
                                logging.warning(
                                    "Skipping invalid or corrupt media file: %s",
                                    item
                                )
                                continue

                    d = os.path.join(work_dir, item)
                    if os.path.isdir(s):
                        shutil.copytree(s, d, symlinks=True, ignore=None)
                    else:
                        shutil.copy2(s, d)
            else:
                shutil.copy2(input_path, work_dir)

            current_path = work_dir

            for i, step in enumerate(self.workflow.steps):
                step_name = step['name']
                params = step["params"].copy()
                # Workflows saved by older GUI versions may carry a
                # literal "kwargs"/"args" entry from signature
                # introspection; it is not a real parameter.
                for variadic in ("kwargs", "args"):
                    value = params.pop(variadic, None)
                    if isinstance(value, dict):
                        params.update(value)

                for p_name, p_value in params.items():
                    if isinstance(p_value, str) and p_value == "{input}":
                        params[p_name] = current_path

                logging.info(
                    f"Running step {i+1}/{len(self.workflow.steps)}.",
                    extra={'props': {
                        'workflow_name': self.workflow.name,
                        'step_name': step_name,
                        'step_number': i + 1,
                        'total_steps': len(self.workflow.steps),
                        'parameters': params
                    }}
                )
                if progress_callback:
                    progress_callback(f"Running step {i+1}/{len(self.workflow.steps)}: {step_name}")

                step_start_time = time.perf_counter()
                try:
                    class_name, method_name = step_name.split(".")
                    cls = self.core_classes.get(class_name)
                    if not cls:
                        raise ValueError(f"Unknown class: {class_name}")

                    method = getattr(cls, method_name)
                    result = method(**params)

                    if result and isinstance(result, str) and os.path.exists(result):
                        current_path = result

                    # 📡 Trace: Log the successful completion of each workflow step with duration.
                    # This provides visibility into the performance characteristics of individual
                    # components within a complex multi-step pipeline.
                    step_duration = time.perf_counter() - step_start_time
                    logging.info(
                        "Step completed successfully.",
                        extra={'props': {
                            'workflow_name': self.workflow.name,
                            'step_name': step_name,
                            'step_number': i + 1,
                            'duration_seconds': round(step_duration, 4)
                        }}
                    )

                except Exception as e:
                    # 📡 Trace: Record step duration even on failure.
                    # Knowing how long a step ran before failing can be a critical
                    # indicator for timeout-related or resource-exhaustion issues.
                    step_duration = time.perf_counter() - step_start_time
                    logging.error(
                        "Workflow step failed.",
                        exc_info=True,
                        extra={'props': {
                            'workflow_name': self.workflow.name,
                            'step_name': step_name,
                            'step_number': i + 1,
                            'parameters': params,
                            'duration_seconds': round(step_duration, 4)
                        }}
                    )
                    if progress_callback:
                        progress_callback(f"Error on step {step_name}: {e}")
                    raise

            target_output = output_path or getattr(self.workflow, "output_dir", None)
            if target_output:
                if progress_callback:
                    progress_callback(f"Exporting outputs to {target_output}")
                self._export_outputs(current_path, target_output)

            # 📡 Trace: Log the successful completion of the workflow with duration.
            duration = time.perf_counter() - start_time
            logging.info(
                "Workflow completed successfully.",
                extra={'props': {
                    'workflow_name': self.workflow.name,
                    'duration_seconds': round(duration, 4)
                }}
            )
            if progress_callback:
                progress_callback("Workflow completed.")
            return target_output
        finally:
            if os.path.exists(work_dir):
                shutil.rmtree(work_dir)

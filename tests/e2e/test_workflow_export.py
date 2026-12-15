import os
import pytest
import shutil
from pathlib import Path
from core.workflow import Workflow, WorkflowEngine

def test_workflow_batch_convert_and_export(tmp_path):
    """
    E2E Test: Verify a user can batch convert files and export the entire project.

    This test simulates a complete user workflow:
    1.  User prepares a folder with multiple files (LRC).
    2.  User creates a workflow to:
        -   Batch convert all LRC files to VTT.
        -   Export (Move) the entire working directory to a final output location.
    3.  User runs the workflow.
    4.  User verifies the output folder contains the converted files.
    """
    # 1. Setup User Data
    user_workspace = tmp_path / "workspace"
    user_workspace.mkdir()

    input_dir = user_workspace / "my_songs"
    input_dir.mkdir()

    final_output_dir = user_workspace / "final_project"
    # Note: final_output_dir should NOT exist for shutil.move to behave as 'rename' if on same filesystem,
    # or it will be created. FileSystemManager.move_file calls shutil.move.

    # Create dummy files
    (input_dir / "song1.lrc").write_text("[00:01.00]Lyric 1", encoding="utf-8")
    (input_dir / "song2.lrc").write_text("[00:02.00]Lyric 2", encoding="utf-8")

    # 2. Define Workflow
    workflow = Workflow("Batch Convert and Export")

    # Step 1: Batch Convert
    # Operates on the working directory ({input}).
    workflow.steps.append({
        "name": "MediaProcessor.batch_convert",
        "params": {
            "directory": "{input}",
            "conversion_type": "subtitle",
            "output_format": "vtt",
            "recursive": False
        }
    })

    # Step 2: Export Project
    # We move the entire working directory ({input}) to the user's final path.
    workflow.steps.append({
        "name": "FileSystemManager.move_file",
        "params": {
            "src": "{input}",
            "dst": str(final_output_dir)
        }
    })

    engine = WorkflowEngine(workflow)

    # 3. Run Workflow
    # Even though FileSystemManager.move_file moves work_dir out, WorkflowEngine
    # must clean up safely without raising FileNotFoundError.
    engine.run(str(input_dir))

    # 4. Verify Output
    # Check that final_output_dir exists and contains VTT files
    assert final_output_dir.exists(), "Output directory was not created/moved"

    vtt_files = list(final_output_dir.glob("*.vtt"))
    assert len(vtt_files) == 2, f"Expected 2 VTT files, found {len(vtt_files)}"

    # Check content
    content1 = (final_output_dir / "song1.vtt").read_text(encoding="utf-8")
    assert "Lyric 1" in content1
    assert "WEBVTT" in content1


def test_workflow_batch_convert_with_output_dir(tmp_path):
    """E2E Test: WorkflowEngine exports results to output_path without a manual move step."""
    input_dir = tmp_path / "my_songs"
    input_dir.mkdir()
    final_output_dir = tmp_path / "exported_songs"

    (input_dir / "song1.lrc").write_text("[00:01.00]Lyric 1", encoding="utf-8")
    (input_dir / "song2.lrc").write_text("[00:02.00]Lyric 2", encoding="utf-8")

    workflow = Workflow("Batch Convert")
    workflow.steps.append({
        "name": "MediaProcessor.batch_convert",
        "params": {
            "directory": "{input}",
            "conversion_type": "subtitle",
            "output_format": "vtt",
            "recursive": False,
        },
    })

    result = WorkflowEngine(workflow).run(str(input_dir), output_path=str(final_output_dir))
    assert result == str(final_output_dir)

    vtt_files = sorted(p.name for p in final_output_dir.glob("*.vtt"))
    assert vtt_files == ["song1.vtt", "song2.vtt"]
    assert "WEBVTT" in (final_output_dir / "song1.vtt").read_text(encoding="utf-8")


def test_workflow_json_output_dir_used_on_run(tmp_path):
    """E2E Test: Saved workflow output_dir is honored when running without explicit output_path."""
    input_dir = tmp_path / "my_songs"
    input_dir.mkdir()
    final_output_dir = tmp_path / "saved_output"
    workflow_file = tmp_path / "workflow.json"

    (input_dir / "song1.lrc").write_text("[00:01.00]Lyric 1", encoding="utf-8")

    workflow = Workflow("Saved Export", output_dir=str(final_output_dir))
    workflow.steps.append({
        "name": "MediaProcessor.batch_convert",
        "params": {
            "directory": "{input}",
            "conversion_type": "subtitle",
            "output_format": "vtt",
            "recursive": False,
        },
    })
    workflow.save(str(workflow_file))

    loaded = Workflow.load(str(workflow_file))
    WorkflowEngine(loaded).run(str(input_dir))

    assert (final_output_dir / "song1.vtt").exists()
    assert "WEBVTT" in (final_output_dir / "song1.vtt").read_text(encoding="utf-8")


def test_workflow_legacy_kwargs_param_ignored(tmp_path):
    """Workflows saved by older GUI versions carry a literal "kwargs": None
    param from signature introspection; the engine must not pass it through
    (batch_convert rejects unknown arguments)."""
    input_dir = tmp_path / "my_songs"
    input_dir.mkdir()
    final_output_dir = tmp_path / "exported_songs"
    (input_dir / "song1.lrc").write_text("[00:01.00]Lyric 1", encoding="utf-8")

    workflow = Workflow("Legacy GUI Save")
    workflow.steps.append({
        "name": "MediaProcessor.batch_convert",
        "params": {
            "directory": "{input}",
            "conversion_type": "subtitle",
            "recursive": False,
            "timeout": None,
            "kwargs": None,
            "output_format": "vtt",
        },
    })
    WorkflowEngine(workflow).run(str(input_dir), output_path=str(final_output_dir))
    assert (final_output_dir / "song1.vtt").exists()

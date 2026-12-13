# Feature Proposal: Workflow Manager

## Problem Statement

Users of the Python Toolbox often need to perform a sequence of operations on the same set of files. For example, a user might need to:

1.  Convert all MKV files in a directory to MP4.
2.  Trim the resulting MP4 files to a specific length.
3.  Rename the trimmed files to a new naming convention.

Currently, this requires running the Media Converter, Media Trimmer, and File Operations tools separately. This process is manual, repetitive, and inefficient, especially for recurring tasks. It increases the cognitive load on the user and introduces a higher chance of manual error.

## Proposed Solution

We propose the creation of a **Workflow Manager**, a new feature that allows users to build, save, and run a series of processing steps as a single, automated workflow.

From a user's perspective, this would work as follows:

1.  **Create a Workflow:** The user would access a new "Workflow Manager" section in the GUI. They could then add steps to their workflow by selecting from the existing tools (e.g., "Add Media Conversion Step," "Add Trimming Step," "Add File Copy Step").
2.  **Configure Steps:** For each step, the user would configure the necessary parameters, just as they would with the individual tools (e.g., selecting output format, trim duration, or renaming pattern).
3.  **Save the Workflow:** The user could save this sequence of steps as a named workflow (e.g., "Podcast Processing Workflow").
4.  **Run the Workflow:** The user could then select a saved workflow, specify an input directory or files, and execute the entire sequence with a single click.

## User Value / Justification

-   **Saves Time and Effort:** Automates repetitive, multi-step tasks, saving users significant time.
-   **Reduces Cognitive Load:** Users no longer need to remember the exact sequence of operations or the specific parameters for each step. The workflow becomes the single source of truth for a complex process.
-   **Ensures Consistency & Reduces Errors:** Guarantees that the same process is followed every time, leading to more reliable and predictable outcomes and minimizing the chance of manual error.
-   **Unlocks Powerful Automation:** Transforms the toolbox from a collection of individual tools into a powerful automation platform, enabling more complex and customized processing pipelines.
-   **Enables 'Fire and Forget' Operations:** Users can start a complex, long-running workflow and let it run unattended in the background, freeing them up to work on other tasks.
-   **Leverages Existing Architecture:** This feature is a natural evolution of the project, building directly on the modular and centralized `core` components.

## High-Level Requirements

-   A new GUI section for creating, editing, and managing workflows.
-   The ability to add, remove, and reorder steps in a workflow, with each step corresponding to a function in the `core` modules (e.g., `MediaProcessor.convert_media`, `FileSystemManager.rename_files`).
-   The ability to configure the parameters for each step within the workflow builder.
-   Functionality to save and load user-defined workflows to/from a file (e.g., JSON or YAML).
-   A mechanism to execute a saved workflow on a user-specified set of files or a directory.
-   Real-time feedback on the progress of the workflow execution, including the current step and overall status.

## Technical Considerations

-   **Workflow Engine:** A central "engine" will be needed to execute the workflow steps in sequence. This engine will be responsible for orchestrating the `core` modules (`MediaProcessor`, `FileSystemManager`, etc.) and managing the data flow between them.
-   **State Management:** The system will need a robust way to manage the state of the files being processed. The output of one step must be reliably passed as the input to the next. Using a temporary working directory for each workflow run could be a viable approach to isolate intermediate files.
-   **GUI Implementation:** The workflow builder UI will need to be dynamic, allowing users to add, remove, and reorder steps. Each step will require a corresponding configuration view that is populated based on the parameters of the selected `core` function.
-   **Extensibility:** The design should be extensible to easily accommodate new tools as they are added to the toolbox. A registration pattern could be used to make new `core` functions automatically available as selectable workflow steps.
-   **Data Format:** Workflows should be saved in a simple, human-readable format like JSON or YAML to allow for easy inspection, editing, and even manual creation.

## Out of Scope (for the initial version)

-   Complex conditional logic (e.g., if/else statements) within workflows.
-   Parallel execution of workflow steps.
-   Integration with external, non-`core` scripts or third-party tools.
-   A command-line interface for running workflows.

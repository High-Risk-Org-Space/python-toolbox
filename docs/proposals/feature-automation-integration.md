# Feature Proposal: Automation Integration

## Problem Statement

The Python Toolbox currently includes a set of powerful browser automation scripts located in the `automation/` directory (e.g., `chrome_spreadsheet_autofilling.py`). However, these scripts are disconnected from the main GUI application. They must be run manually from the command line and have their own separate dependency management (`automation/requirements.txt`). This creates a disjointed user experience and prevents users from leveraging the full power of the toolbox from a single, unified interface.

## Proposed Solution

We propose the **Integration of Automation Scripts** into the main Python Toolbox GUI. This initiative will bring the existing browser automation capabilities into the primary application, making them accessible alongside the file and media manipulation tools.

The proposed solution involves:

1.  **A New "Automation" Menu:** A new top-level menu (or a new section within an existing menu) will be added to the GUI to house the automation tools.
2.  **GUI Wrappers for Scripts:** Each automation script will be given a dedicated GUI frame, consistent with the existing tool design. This will allow users to configure and run the automation tasks without touching the command line.
3.  **Unified Dependency Management:** The dependencies required for the automation scripts will be integrated into the main application's dependency management strategy, with clear instructions for the user on how to install them.

## User Value / Justification

-   **Unified User Experience:** Provides a single, consistent interface for all the toolbox's capabilities, making it easier for users to discover and use the automation features.
-   **Increased Accessibility:** Lowers the barrier to entry for using the automation scripts, as users will no longer need to be comfortable with the command line.
-   **Centralized Control and Feedback:** Allows for a consistent way to provide users with real-time feedback, status updates, and error reporting for automation tasks, just like the other tools in the GUI.
-   **Strategic Cohesion:** Aligns with the project's overall goal of providing a full-featured, centralized toolbox by bringing all core functionality under one roof.

## High-Level Requirements

-   A new "Automation" menu item in the main GUI application.
-   A new GUI frame for the "Chrome Spreadsheet Autofilling" tool.
-   The ability for the user to configure the necessary parameters for the autofilling script (e.g., file paths, target URLs) from within the GUI.
-   A "Run" button that executes the automation script in a separate thread to keep the GUI responsive.
-   Real-time logging of the automation script's progress and status messages displayed in the GUI's status bar or a dedicated log window.
-   Clear instructions for the user on how to install the additional dependencies required for the automation tools (e.g., `pip install -r automation/requirements.txt`).

## Technical Considerations

-   **Dependency Management:** The automation scripts have their own `requirements.txt`. A key decision will be how to manage these. We could either merge them into the main `requirements.txt` or, to keep the core application lightweight, provide a separate installation option (e.g., a button in the GUI that triggers the installation). The latter is recommended to maintain the separation of concerns.
-   **GUI Implementation:** The new GUI frame should be built using the existing `BaseFrame` class in `utils/gui.py` to ensure a consistent look and feel.
-   **Process Execution:** The automation script will need to be launched as a separate process from the GUI to avoid blocking the event loop. The `subprocess` module would be a suitable tool for this.
-   **Inter-Process Communication:** A mechanism will be needed for the running automation script to send status updates back to the GUI. A queue or a dedicated logging handler could be used for this purpose.

## Out of Scope (for the initial version)

-   The creation of new automation scripts (the focus is on integrating existing ones).
-   A generalized framework for creating new automation tasks from within the GUI.
-   The automatic installation of browser drivers (e.g., ChromeDriver), which will remain a user prerequisite.

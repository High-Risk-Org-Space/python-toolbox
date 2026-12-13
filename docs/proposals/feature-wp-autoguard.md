# Feature Proposal: WP AutoGuard

## Problem Statement

Managing and maintaining a WordPress website is a critical but risky task. Core, theme, and plugin updates are necessary for security and functionality, but they can unexpectedly break a site, leading to downtime, data loss, or a damaged user experience. Verifying a site's integrity after every update is a manual, time-consuming, and error-prone process that often involves visually checking multiple pages and testing key functionalities.

## Proposed Solution

We propose the creation of **WP AutoGuard**, a new, specialized module within the Python Toolbox that acts as a zero-trust, local-first WordPress maintenance agent. This tool will automate the entire update-and-verify lifecycle, ensuring site stability without relying on external services.

The agent will operate as a **Deterministic Template Engine**, following a precise, reliable sequence of steps:

1.  **Pre-flight Checks:** Verify the site is online and healthy before starting.
2.  **Create Safety Net:** Automatically trigger a full site backup using a configured plugin (e.g., UpdraftPlus via WP-CLI).
3.  **Capture Baseline:** Take "before" screenshots of key pages (e.g., Home, Contact, Shop) and perform functional "heartbeat" checks (e.g., test a login, submit a form).
4.  **Perform Updates:** Intelligently update WordPress core, themes, and plugins using WP-CLI.
5.  **Verify Integrity:** Capture "after" snapshots and re-run the functional heartbeat checks. Compare the "before" and "after" states using visual diffing and functional test results.
6.  **Report or Rollback:** If the site's integrity is verified (e.g., visual changes are below a set threshold and all tests pass), report success via notifications. If a discrepancy is detected, automatically trigger a restore from the backup and alert the user to the failure.

## User Value / Justification

-   **Reduces Risk & Prevents Downtime:** Automates pre-update backups and post-update verification, catching issues before they affect users and automatically rolling back failed updates.
-   **Saves Significant Time:** Eliminates the hours of manual work required to safely update and test a WordPress site.
-   **Provides Peace of Mind:** A "fire and forget" solution for WordPress maintenance, providing assurance that updates are applied safely.
-   **Privacy-First:** Operates entirely locally. Site credentials, data, and snapshots never leave the user's machine.
-   **Evidence-Based Verification:** Goes beyond simple command success codes by using visual and functional evidence to prove the site is still working as expected.

## High-Level Requirements

-   A new GUI section for configuring and running WP AutoGuard tasks.
-   Integration with WP-CLI for core WordPress operations (updates, backups).
-   Integration with a headless browser (e.g., Playwright) for visual snapshots and functional testing.
-   A visual diffing engine to compare "before" and "after" screenshots.
-   Automated rollback functionality that triggers a restore command on verification failure.
-   A system for defining "heartbeat" tests (e.g., pages to snapshot, forms to test).
-   Support for notifications via webhooks (e.g., Slack, Discord).

## Technical Considerations

-   **Prerequisites:** The user's environment will need `WP-CLI` and a compatible backup plugin with a CLI interface.
-   **Configuration:** The tool will require a configuration interface where users can provide the path to their WordPress installation, list key pages for snapshots, and input webhook URLs.
-   **Modularity:** This feature would be a new, self-contained module within the toolbox. Its dependencies (e.g., `playwright`, `pillow`) should be managed separately to avoid bloating the core application's requirements.
-   **Visual Diffing:** The `Pillow` library or a similar tool can be used for pixel-level image comparison. A configurable threshold will be needed to account for minor, expected changes (e.g., dynamic content like ads).

## Out of Scope (for the initial version)

-   Initial WordPress site setup or installation.
-   Management of WordPress content (e.g., creating or editing posts).
-   Real-time security monitoring or malware scanning.
-   Compatibility with every possible WordPress plugin and theme (the focus will be on a robust, generic process).

## 2026-02-03 - [Consolidated Instrumentation of Core Execution Engines]
**Insight:** The application uses several distinct but architecturally similar engines for batch processing (files, web automation, and workflows). These engines lacked high-level telemetry for duration and configuration context, creating a "black hole" in production observability. Standardizing on `time.perf_counter()` for duration and `extra={'props': {...}}` for structured context ensures consistent monitoring across the system.
**Action:** When instrumenting new core execution paths, always record start/end events with duration metrics and avoid logging potentially sensitive data like full CDP URLs.

## 2025-02-04 - [Structured Context for External Tool Failures]
**Insight:** External command-line tools (ffmpeg, optipng, etc.) are common failure points in media processing. Logging only the error message or exit code creates a "diagnostic gap". Including stdout, stderr, and execution duration in structured context allows for immediate root-cause analysis without needing to manually reproduce the failure.
**Action:** Always capture and log `stdout` and `stderr` (truncated if necessary) in structured context when an external process fails or times out.

## 2026-02-24 - [Step-Level Duration Metrics for Workflows]
**Insight:** Workflow engines orchestrate diverse operations, making it difficult to pinpoint bottlenecks without granular telemetry. Adding per-step duration metrics using `time.perf_counter()` in the `WorkflowEngine.run` loop provides immediate visibility into which component of a multi-step pipeline is slow or failing, significantly reducing mean time to recovery (MTTR) for workflow failures.
**Action:** When instrumenting orchestration layers (workflows, pipelines, batch jobs), prioritize per-step timing over just global duration to provide actionable performance data.

## 2026-03-17 - [Duration Metrics for Browser Actions]
**Insight:** Web automation steps (clicks, navigation, form filling) are notoriously flaky and performance-variable. Wrapping these in a centralized `_action` helper with `time.perf_counter()` and structured logging context provides a granular performance audit trail. This allows for pinpointing exactly which interaction is causing a "hang" or failure without needing to add individual logs to every step.
**Action:** Always use centralized action wrappers for browser interactions to ensure consistent duration telemetry and success/failure tracking.

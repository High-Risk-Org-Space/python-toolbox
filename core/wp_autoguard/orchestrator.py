import logging
import asyncio
import os
import uuid
import time
from datetime import datetime
from .config import WPAutoGuardConfig
from .cli_wrapper import CLIWrapper, validate_wp_root
from .browser_bot import BrowserBot
from .visual_engine import VisualEngine

BROWSER_STRATEGY_REFUSAL = (
    "Browser strategy refused: it has no local restorable backup / "
    "automatic rollback path, so running updates through it would be "
    "half-safe. Use the CLI strategy (WP-CLI + local site path) for "
    "updates; the browser is still used for screenshots."
)


class Orchestrator:
    async def generate_report(self, run_dir, status, run_id, bots):
        """Generates a markdown report of the run."""
        try:
            report_path = os.path.join(run_dir, "report.md")
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            with open(report_path, "w", encoding="utf-8") as f:
                f.write("# WP AutoGuard Run Report\n\n")
                f.write(f"**Run ID:** `{run_id}`\n")
                f.write(f"**Date:** {timestamp}\n")
                f.write(f"**Status:** {status}\n\n")

                f.write("## 1. Execution Summary\n")
                f.write(f"- **Strategy:** {self.strategy}\n")
                f.write(f"- **Site URL:** {self.config.get('site_url')}\n")
                f.write(f"- **Visual threshold:** "
                        f"{self.config.get('visual_threshold')}\n")
                f.write(f"- **Backup:** {self.backup_dir or 'none'}\n")
                f.write(f"- **Rollback:** {self.rollback_outcome}\n\n")

                all_events = []
                for bot in bots:
                    if bot and hasattr(bot, 'events'):
                        all_events.extend(bot.events)
                # The visual bot may be the same object as self.browser.
                seen, unique = set(), []
                for evt in all_events:
                    if id(evt) not in seen:
                        seen.add(id(evt))
                        unique.append(evt)
                all_events = sorted(unique,
                                    key=lambda x: x.get('timestamp', ''))

                f.write("## 2. Intelligent Alerts & Deviations\n")
                if not all_events:
                    f.write("_No significant deviations or errors detected._\n")
                else:
                    for evt in all_events:
                        etype = evt.get('type', 'unknown').upper()
                        ts = evt.get('timestamp', '').split('T')[-1]
                        if etype == 'DEVIATION':
                            f.write(f"### ⚠️ DEVIATION ({ts})\n")
                            f.write(f"- **Issue:** {evt.get('issue')}\n")
                            f.write(f"- **Strategy:** {evt.get('strategy')}\n")
                            f.write(f"- **Outcome:** {evt.get('outcome')}\n\n")
                        elif etype == 'INTELLIGENT_ALERT':
                            f.write(f"### 🚨 INTELLIGENT ALERT ({ts})\n")
                            f.write(f"- **Context:** {evt.get('context')}\n")
                            for err in evt.get('errors', []):
                                f.write(f"  - {err}\n")
                            f.write("\n")
                        elif etype == 'FAILURE_CONTEXT':
                            f.write(f"### ❌ FAILURE CONTEXT ({ts})\n")
                            f.write(f"- **Action:** {evt.get('action')}\n")
                            f.write(f"- **Screenshot:** [View Image]"
                                    f"({os.path.basename(evt.get('screenshot'))})\n")
                            f.write(f"- **HTML Dump:** [View HTML]"
                                    f"({os.path.basename(evt.get('html'))})\n\n")

                f.write("## 3. Verification Results\n")
                if self.verification_results:
                    for line in self.verification_results:
                        f.write(f"- {line}\n")
                else:
                    f.write("Verification did not run.\n")
                f.write("\n## 4. Backup & Rollback\n")
                f.write(f"- Backup directory: `{self.backup_dir or 'none'}`\n")
                f.write(f"- Rollback outcome: {self.rollback_outcome}\n")
                if "ROLLED_BACK" in status:
                    f.write("- The site was automatically restored to the "
                            "pre-update snapshot (files + database).\n")
                elif "ROLLBACK_FAILED" in status:
                    f.write("- **Automatic rollback FAILED.** Restore "
                            "manually from the backup directory above "
                            "(files/ + database.sql) before using the site.\n")

            self.logger.info(f"Detailed Run Report generated: {report_path}")
        except Exception as e:
            self.logger.error(f"Failed to generate report: {e}")

    def __init__(self, config: WPAutoGuardConfig):
        self.config = config
        self.logger = logging.getLogger("WPAutoGuard.Orchestrator")
        if not self.logger.handlers:
            import sys
            handler = logging.StreamHandler(sys.stdout)
            handler.setLevel(logging.INFO)
            handler.setFormatter(logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)

        self.visual = VisualEngine()
        self.backup_dir = None
        self.rollback_outcome = "not needed"
        self.verification_results = []
        self.headless = bool(self.config.get("headless", False))

        self.strategy = self.config.get("strategy", "cli")
        if self.strategy == "cli":
            self.cli = CLIWrapper(self.config.get("wp_cli_path"))
            self.browser = None
        else:
            self.cli = None
            self.browser = BrowserBot(
                self.get_login_url(),
                self.config.get("admin_user"),
                self.config.get("admin_pass"),
                headless=self.headless,
            )

    def get_login_url(self):
        base = (self.config.get("site_url") or "").rstrip("/")
        return f"{base}/wp-login.php"

    async def _rollback(self, site_path, visual_bot, base_url,
                        baseline_home, run_dir) -> bool:
        """Restore the snapshot and verify the site responds again."""
        self.logger.error("Triggering automatic rollback...")
        if not self.cli.restore_backup(site_path, self.backup_dir):
            self.rollback_outcome = "FAILED"
            return False
        # Verify the site responds: fresh homepage capture must succeed.
        rollback_dir = os.path.join(run_dir, "post_rollback")
        os.makedirs(rollback_dir, exist_ok=True)
        shot = os.path.join(rollback_dir, "home.png")
        captured = False
        for _attempt in range(2):
            if await self.visual.capture_snapshot(
                    visual_bot.page, base_url, shot):
                captured = True
                break
        if not captured:
            self.logger.error(
                "Rollback restored files/DB but the site did not respond "
                "to a homepage capture.")
            self.rollback_outcome = "restored but site did not respond"
            return False
        if baseline_home and os.path.exists(baseline_home):
            threshold = self.config.get("visual_threshold", 0.05)
            matches = self.visual.compare_images(
                baseline_home, shot, threshold)
            self.verification_results.append(
                f"Post-rollback homepage vs baseline: "
                f"{'matches within threshold' if matches else 'DIFFERS'}")
        self.rollback_outcome = "succeeded (site restored and responding)"
        return True

    async def run(self) -> str:
        """Run one update cycle; returns the final status string."""
        self.logger.info(
            f"Starting WP AutoGuard with strategy: {self.strategy}")
        start_time = time.perf_counter()
        run_id = str(uuid.uuid4())
        run_base = self.config.get("run_base_dir") or "snapshots"
        run_dir = os.path.join(run_base, run_id)
        pre_update_dir = os.path.join(run_dir, "pre_update")
        post_update_dir = os.path.join(run_dir, "post_update")
        os.makedirs(pre_update_dir, exist_ok=True)
        os.makedirs(post_update_dir, exist_ok=True)
        self.logger.info(f"Run ID: {run_id}")
        self.logger.info(f"Snapshots will be stored in: {run_dir}")

        run_status = "UNKNOWN"
        visual_bot = None
        bot_started = False
        try:
            if self.strategy != "cli":
                # Fail closed: no restorable local backup/rollback exists
                # for browser-driven updates, so never run them half-safe.
                self.logger.error(BROWSER_STRATEGY_REFUSAL)
                self.verification_results.append(BROWSER_STRATEGY_REFUSAL)
                run_status = "REFUSED_BROWSER_STRATEGY_NO_ROLLBACK"
                return run_status

            site_path = self.config.get("site_path", ".")
            if validate_wp_root(site_path) is None:
                self.logger.error(
                    f"site_path {site_path!r} is not a safe WordPress "
                    "root; aborting before any change.")
                run_status = "FAILED_INVALID_SITE_PATH"
                return run_status
            if not self.cli.check_deps():
                self.logger.error("WP-CLI not found.")
                run_status = "FAILED_WP_CLI_NOT_FOUND"
                return run_status

            visual_bot = BrowserBot("", "", "", headless=self.headless)
            visual_bot.set_run_context(run_dir)
            if not await visual_bot.start():
                self.logger.error("Failed to start browser. Aborting.")
                run_status = "FAILED_BROWSER_START"
                return run_status
            bot_started = True

            urls = self.config.get("urls_to_check", ["/"])
            base_url = self.config.get("site_url")

            # 1. Capture baseline. A failed baseline means verification
            #    would be meaningless, so abort before updating.
            self.logger.info("Step 1: Capturing Baseline Snapshots...")
            for path in urls:
                full_url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
                filename = f"{path.strip('/').replace('/', '_') or 'home'}.png"
                if not await self.visual.capture_snapshot(
                        visual_bot.page, full_url,
                        os.path.join(pre_update_dir, filename)):
                    self.logger.error(
                        f"Baseline capture failed for {path}; aborting "
                        "before any update.")
                    run_status = "FAILED_BASELINE_CAPTURE"
                    return run_status

            # 2. Verified restorable backup outside the web root.
            #    Fail closed: no verified backup = no update.
            self.logger.info("Step 2: Creating verified backup...")
            self.backup_dir = os.path.join(
                os.path.realpath(run_dir), "backup")
            if not self.cli.create_backup(site_path, self.backup_dir):
                self.logger.error(
                    "Backup failed or unverifiable. Aborting update.")
                run_status = "FAILED_BACKUP"
                return run_status

            # 3. Update. Any failure triggers rollback.
            self.logger.info("Step 3: Performing Updates...")
            update_start = time.perf_counter()
            core_ok = self.cli.update_core(site_path)
            plugins_ok = self.cli.update_plugins(site_path) if core_ok \
                else False
            baseline_home = os.path.join(pre_update_dir, "home.png")
            if not (core_ok and plugins_ok):
                self.logger.error(
                    "Updates failed or incomplete; rolling back.")
                rolled = await self._rollback(
                    site_path, visual_bot, base_url, baseline_home, run_dir)
                run_status = ("FAILED_UPDATE_ROLLED_BACK" if rolled
                              else "FAILED_UPDATE_ROLLBACK_FAILED")
                return run_status
            self.logger.info(
                "Updates completed successfully.",
                extra={'props': {'duration_seconds':
                                 round(time.perf_counter() - update_start, 4)}})

            # 4. Verify visually against the configured threshold.
            self.logger.info("Step 4: Verifying Integrity...")
            threshold = self.config.get("visual_threshold", 0.05)
            all_checks_passed = True
            for path in urls:
                full_url = f"{base_url.rstrip('/')}/{path.lstrip('/')}"
                filename = f"{path.strip('/').replace('/', '_') or 'home'}.png"
                baseline_path = os.path.join(pre_update_dir, filename)
                compare_path = os.path.join(post_update_dir, filename)
                captured = await self.visual.capture_snapshot(
                    visual_bot.page, full_url, compare_path)
                fraction = self.visual.diff_fraction(
                    baseline_path, compare_path) if captured else None
                passed = captured and self.visual.compare_images(
                    baseline_path, compare_path, threshold)
                self.verification_results.append(
                    f"{path}: diff "
                    f"{'n/a (capture failed)' if fraction is None else format(fraction, '.4%')}"
                    f" vs threshold {threshold} -> "
                    f"{'PASS' if passed else 'FAIL'}")
                if not passed:
                    all_checks_passed = False
                    self.logger.warning(
                        f"Visual regression detected on {path}")

            if all_checks_passed:
                self.logger.info("SUCCESS: Site verification passed.")
                run_status = "SUCCESS"
            else:
                self.logger.error(
                    "FAILURE: Site verification failed; rolling back.")
                rolled = await self._rollback(
                    site_path, visual_bot, base_url, baseline_home, run_dir)
                run_status = ("FAILED_VERIFICATION_ROLLED_BACK" if rolled
                              else "FAILED_VERIFICATION_ROLLBACK_FAILED")
            return run_status

        except Exception as e:
            self.logger.error(f"Orchestrator unexpected error: {e}")
            run_status = f"CRASHED: {str(e)}"
            return run_status
        finally:
            if bot_started and visual_bot is not None:
                await visual_bot.stop()
            self.logger.info(
                "WP AutoGuard run finished.",
                extra={'props': {
                    'run_id': run_id, 'status': run_status,
                    'duration_seconds':
                        round(time.perf_counter() - start_time, 4)}})
            bots = [b for b in (self.browser, visual_bot) if b is not None]
            await self.generate_report(run_dir, run_status, run_id, bots)


def run_update_process():
    """Entry point for standalone script."""
    logging.basicConfig(level=logging.INFO)
    config = WPAutoGuardConfig()
    orchestrator = Orchestrator(config)
    return asyncio.run(orchestrator.run())

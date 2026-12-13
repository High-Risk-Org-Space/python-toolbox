import logging
import asyncio
import os
import time
from datetime import datetime

def find_chrome_executable() -> str:
    """Find Chrome executable automatically"""
    possible_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%PROGRAMFILES%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%PROGRAMFILES(X86)%\Google\Chrome\Application\chrome.exe"),
        "/usr/bin/google-chrome",
        "/opt/google/chrome/chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    
    for path in possible_paths:
        if os.path.isfile(path):
            return path
    return None

class BrowserBot:
    def __init__(self, login_url, username, password, headless=False):
        self.login_url = login_url
        self.username = username
        self.password = password
        # Headless lets AutoGuard run on machines without a display.
        # The GUI defaults to headed so a human can watch the run.
        self.headless = bool(headless)
        self.logger = logging.getLogger("WPAutoGuard.Browser")
        self.browser = None
        self.page = None
        self.playwright = None
        self.events = [] # Track significant events for the final report
        
        # Default directories (fallback)
        self.history_dir = os.path.join("snapshots", "history")
        self.fail_dir = os.path.join("snapshots", "failures")
        # No makedirs here, wait for context or lazy create

    def set_run_context(self, run_dir):
        """Sets the directory context for the current run."""
        self.history_dir = os.path.join(run_dir, "operational")
        self.fail_dir = os.path.join(run_dir, "failures")
        os.makedirs(self.history_dir, exist_ok=True)
        os.makedirs(self.fail_dir, exist_ok=True)

    async def start(self):
        from playwright.async_api import async_playwright
        self.playwright = await async_playwright().start()

        args = {"headless": self.headless}
        executable = find_chrome_executable()
        if executable:
            self.logger.info(f"Using system Chrome: {executable}")
            args["executable_path"] = executable
        else:
             self.logger.warning("System Chrome not found. Relying on Playwright installed browsers.")

        try:
            self.browser = await self.playwright.chromium.launch(**args)
            self.page = await self.browser.new_page()
            return True
        except Exception as e:
            self.logger.error(f"Failed to launch browser: {e}")
            if "executable doesn't exist" in str(e).lower() and not executable:
                 self.logger.error("Please ensure Chrome is installed or run 'playwright install'.")
            return False

    async def stop(self):
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def _capture_failure_context(self, action_name):
        """Captures screenshot and HTML when an action fails."""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            shot_path = os.path.join(self.fail_dir, f"FAIL_{timestamp}_{action_name}.png")
            html_path = os.path.join(self.fail_dir, f"FAIL_{timestamp}_{action_name}.html")
            
            if self.page:
                await self.page.screenshot(path=shot_path)
                with open(html_path, "w", encoding="utf-8") as f:
                    f.write(await self.page.content())
                
                self.logger.error(f"Captured failure context:\n  Screenshot: {shot_path}\n  HTML: {html_path}")
                
                self.events.append({
                    "type": "failure_context",
                    "action": action_name,
                    "screenshot": shot_path,
                    "html": html_path,
                    "timestamp": datetime.now().isoformat()
                })
        except Exception as e:
            self.logger.error(f"Failed to capture failure context: {e}")

    async def _capture_success_step(self, action_name):
        """Captures screenshot for successful step history."""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            shot_path = os.path.join(self.history_dir, f"OK_{timestamp}_{action_name}.png")
            if self.page:
                 await self.page.screenshot(path=shot_path)
                 self.logger.info(f"Evidence saved: {shot_path}")
        except Exception as e:
             self.logger.warning(f"Failed to capture step screenshot: {e}")

    async def scan_for_errors(self, context: str):
        """Scans the page for common WordPress error notices or critical failures."""
        try:
            # Common WP Error Selectors
            error_selectors = [
                ".notice.notice-error", 
                ".error", 
                "#login_error", 
                ".update-message.notice-error"
            ]
            
            found_errors = []
            for sel in error_selectors:
                elements = await self.page.query_selector_all(sel)
                for el in elements:
                    if await el.is_visible():
                        text = await el.inner_text()
                        # Ignore some benign notices if necessary, but generally log all errors
                        if text.strip():
                            found_errors.append(f"Selector '{sel}': {text.strip()}")

            # Check for Critical Error text (white screen of death often has specific text)
            content = await self.page.content()
            if "There has been a critical error on this website" in content:
                found_errors.append("Critical Error detected in page content.")

            if found_errors:
                self.logger.error(f"⚠️ INTELLIGENT ALERT: Issues detected during '{context}':")
                for err in found_errors:
                    self.logger.error(f"  -> {err}")
                
                self.events.append({
                    "type": "intelligent_alert",
                    "context": context,
                    "errors": found_errors,
                     "timestamp": datetime.now().isoformat()
                })
                
                await self._capture_failure_context(f"DETECTED_ERR_{context}")
                
        except Exception as e:
            self.logger.warning(f"Error scanner failed (ironic): {e}")

    def log_deviation(self, issue: str, strategy: str, outcome: str):
        """Standardized logging for unexpected events and workarounds."""
        self.logger.warning(f"⚠️ DEVIATION DETECTED")
        self.logger.warning(f"   Issue:    {issue}")
        self.logger.warning(f"   Strategy: {strategy}")
        self.logger.warning(f"   Outcome:  {outcome}")
        
        self.events.append({
            "type": "deviation",
            "issue": issue,
            "strategy": strategy,
            "outcome": outcome,
            "timestamp": datetime.now().isoformat()
        })

    async def _action(self, action_name, func, *args, **kwargs):
        """Helper to log actions verbosely and capture evidence."""
        # 📡 Trace: Instrument all browser actions with duration metrics.
        # This provides visibility into the performance of individual steps
        # during complex web automation tasks.
        start_perf = time.perf_counter()
        target = args[0] if args else 'Page'
        try:
            desc = kwargs.pop('desc', '')
            details = f"Action: {action_name} | Target: {target} | {desc}"
            self.logger.info(
                f"START > {details}",
                extra={'props': {
                    'action': action_name,
                    'target': target,
                    'description': desc
                }}
            )
            result = await func(*args, **kwargs)
            
            # Additional logging for response objects (e.g. from goto)
            if result and hasattr(result, 'status') and hasattr(result, 'url'):
                self.logger.info(f"RESPONSE > Status: {result.status} | URL: {result.url}")

            duration = time.perf_counter() - start_perf
            self.logger.info(
                f"DONE  > {details} (Duration: {round(duration, 2)}s)",
                extra={'props': {
                    'action': action_name,
                    'target': target,
                    'duration_seconds': round(duration, 4)
                }}
            )
            
            # Capture success evidence
            await self._capture_success_step(action_name)
            
            # Intelligent Error Scanning
            await self.scan_for_errors(action_name)
            
            return result
        except Exception as e:
            duration = time.perf_counter() - start_perf
            self.logger.error(
                f"FAIL  > {action_name} failed after {round(duration, 2)}s: {e}",
                extra={'props': {
                    'action': action_name,
                    'target': target,
                    'duration_seconds': round(duration, 4)
                }}
            )
            await self._capture_failure_context(action_name)
            raise

    async def _goto(self, url, desc=""):
        await self._action("Navigate", self.page.goto, url, desc=desc)

    async def _click(self, selector, desc=""):
        await self._action("Click", self.page.click, selector, desc=desc)

    async def _fill(self, selector, value, desc=""):
        await self._action("Fill", self.page.fill, selector, value, desc=f"{desc} (Value: *****)" if "pass" in selector else f"{desc} (Value: {value})")

    async def _check(self, selector, desc=""):
        await self._action("Check", self.page.check, selector, desc=desc)

    async def login(self, retries=1) -> bool:
        for attempt in range(retries + 1):
            try:
                await self._goto(self.login_url, "To Login Page")
                
                # Check if already logged in
                if await self.page.query_selector("li#wp-admin-bar-my-account"):
                    self.logger.info("Already logged in.")
                    return True

                await self._fill("input#user_login", self.username, "Username")
                await self._fill("input#user_pass", self.password, "Password")
                
                # Check for "Remember Me" - helps with session persistence
                if await self.page.query_selector("input#rememberme"):
                     await self._check("input#rememberme", "Remember Me")

                await self._click("input#wp-submit", "Login Button")
                
                # Wait for either success (admin bar) or failure (error message)
                # We race these conditions or wait for one to appear.
                try:
                    await self.page.wait_for_selector("li#wp-admin-bar-my-account", timeout=10000)
                    self.logger.info("Login successful.")
                    return True
                except:
                    # Login probably failed, check for errors
                    error_el = await self.page.query_selector("#login_error")
                    if error_el:
                        error_text = await error_el.inner_text()
                        if "cookies" in error_text.lower():
                            self.log_deviation(
                                issue="WP reported 'Cookies are blocked'",
                                strategy="Attempt direct navigation to 'wp-admin/' to bypass false positive error page.",
                                outcome="Initiating..."
                            )
                            
                            # Workaround: valid session might exist despite error
                            # login_url is .../wp-login.php, so replacing to wp-admin/ is correct
                            admin_url = self.login_url.replace("wp-login.php", "wp-admin/")
                            await self._goto(admin_url, "Direct Admin Access (Cookie Workaround)")
                            
                            if await self.page.query_selector("li#wp-admin-bar-my-account"):
                                self.log_deviation(
                                    issue="Cookies blocked error",
                                    strategy="Direct Admin Access",
                                    outcome="SUCCESS - Session is valid."
                                )
                                return True
                            
                            self.log_deviation(
                                issue="Cookies blocked error",
                                    strategy="Direct Admin Access",
                                    outcome="FAILED - Session invalid. Retrying standard login..."
                            )
                            continue # Loop to retry
                        else:
                            self.logger.error(f"Login failed. WP Error Message: '{error_text}'")
                            return False
                    else:
                        self.logger.error("Login timed out. No admin bar and no error message found.")
                        # Could be 2FA or captcha?
                        return False

            except Exception as e:
                self.logger.error(f"Login attempt {attempt+1} exception: {e}")
                if attempt == retries:
                    return False
        
        return False

    async def install_plugin(self, plugin_slug: str, plugin_name: str) -> bool:
        """Installs and activates a plugin from the repository."""
        try:
            self.logger.info(f"Attempting to install plugin: {plugin_name}...")
            
            # Go to Add New Plugin
            # Fix: wp-login.php -> wp-admin/plugin-install.php
            install_url = self.login_url.replace("wp-login.php", "wp-admin/plugin-install.php")
            await self._goto(install_url, "Add New Plugin Page")
            
            # Search
            await self._fill("input#search-plugins", plugin_slug, f"Search for {plugin_slug}")
            # Wait for search debounce
            await asyncio.sleep(2)
            
            # Wait for results
            # The card usually has a class 'plugin-card-{slug}'
            card_selector = f".plugin-card-{plugin_slug}"
            try:
                await self.page.wait_for_selector(card_selector, timeout=10000)
            except:
                self.logger.error(f"Plugin {plugin_slug} not found in search results.")
                return False
            
            # Check if already installed but not active?
            # If so, button might say "Activate"
            
            # Click Install Now
            install_btn = f"{card_selector} .install-now"
            activate_btn = f"{card_selector} .activate-now"
            
            if await self.page.query_selector(install_btn):
                 if await self.page.is_visible(install_btn):
                    await self._click(install_btn, f"Install {plugin_name}")
                    # Wait for Activation button to appear (it replaces Install button)
                    await self.page.wait_for_selector(activate_btn, timeout=60000) 
            
            # Click Activate
            if await self.page.query_selector(activate_btn):
                 self.logger.info("Activating plugin...")
                 await self._click(activate_btn, f"Activate {plugin_name}")
                 await self.page.wait_for_load_state("networkidle")
                 self.logger.info(f"{plugin_name} installed and activated.")
                 return True
            
            # If we are here, maybe it was already active?
            self.logger.info(f"{plugin_name} seems to be already active or state unclear.")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to install {plugin_name}: {e}")
            return False

    async def trigger_updraft_backup(self) -> bool:
        """Triggers UpdraftPlus backup via UI."""
        try:
            self.logger.info("Navigating to UpdraftPlus settings...")
            # Fix: wp-login.php -> wp-admin/options-general.php
            admin_base = self.login_url.replace("wp-login.php", "wp-admin/options-general.php?page=updraftplus")
            await self._goto(admin_base, "UpdraftPlus Settings")
            
            backup_btn_selector = "#updraft-backup-now-button"
            try:
                await self.page.wait_for_selector(backup_btn_selector, timeout=10000)
            except:
                self.log_deviation(
                    issue="UpdraftPlus 'Backup Now' button not found",
                    strategy="Auto-Install 'updraftplus' plugin",
                    outcome="Initiating..."
                )
                
                if await self.install_plugin("updraftplus", "UpdraftPlus"):
                    self.logger.info("Installation success. Retrying navigation to settings...")
                    await self._goto(admin_base, "UpdraftPlus Settings (Retry)")
                    try:
                         await self.page.wait_for_selector(backup_btn_selector, timeout=10000)
                         self.log_deviation(
                            issue="Missing UpdraftPlus", 
                            strategy="Auto-Install", 
                            outcome="SUCCESS - Plugin installed and Button Found"
                        )
                    except:
                        self.log_deviation(
                            issue="Missing UpdraftPlus", 
                            strategy="Auto-Install", 
                            outcome="FAILED - Button still missing after install"
                        )
                        return False
                else:
                     self.log_deviation(
                        issue="Missing UpdraftPlus", 
                        strategy="Auto-Install", 
                        outcome="FAILED - Installation unsuccessful"
                    )
                     return False

            await self._click(backup_btn_selector, "'Backup Now' Button")
            
            modal_btn_selector = "#updraft-backupnow-button-two"
            await self.page.wait_for_selector(modal_btn_selector, timeout=5000)
            await self._click(modal_btn_selector, "Confirm Backup in Modal")
            
            self.logger.info("Backup started. Waiting 10s for initialization...")
            await asyncio.sleep(10)
            
            return True
        except Exception as e:
             self.logger.error(f"Backup trigger failed: {e}")
             return False

    async def trigger_update(self) -> bool:
        """Goes to Updates page and updates all."""
        try:
            self.logger.info("Navigating to Updates page...")
            # Fix: wp-login.php -> wp-admin/update-core.php
            admin_base = self.login_url.replace("wp-login.php", "wp-admin/update-core.php")
            await self._goto(admin_base, "WP Updates Page")
            
            # 1. Update Core
            core_update_btn = 'form[name="upgrade"] input[type="submit"][name="upgrade"]'
            if await self.page.query_selector(core_update_btn):
                 self.logger.info("Core update available. Applying...")
                 await self._click(core_update_btn, "Core Update Button")
                 await self.page.wait_for_load_state("networkidle")
                 self.logger.info("Core update process triggered/completed.")
                 await self._goto(admin_base, "Return to Updates Page")
            else:
                self.logger.info("No core updates needed.")

            # 2. Update Plugins
            plugin_chk = '#plugins-select-all'
            if await self.page.query_selector(plugin_chk):
                self.logger.info("Plugins to update found.")
                
                # Get count of plugins
                # Assuming tr.plugin-update-tr exists for each plugin
                count = await self.page.locator("#update-plugins-table tbody tr.plugin-update-tr").count()
                self.logger.info(f"Found {count} plugins to update.")
                
                await self._check(plugin_chk, "Select All Plugins")
                
                plugin_btn = '#upgrade-plugins'
                if await self.page.query_selector(plugin_btn):
                    await self._click(plugin_btn, "Update Plugins Button")
                    await self.page.wait_for_load_state("networkidle")
                    self.logger.info("Plugin updates triggered.")
            else:
                self.logger.info("No plugin updates needed.")

            # 3. Update Themes
            await self._goto(admin_base, "Return to Updates Page")
            theme_chk = '#themes-select-all'
            if await self.page.query_selector(theme_chk):
                self.logger.info("Themes to update found.")
                
                count = await self.page.locator("#update-themes-table tbody tr").count()
                self.logger.info(f"Found {count} themes to update.")

                await self._check(theme_chk, "Select All Themes")
                
                theme_btn = '#upgrade-themes'
                if await self.page.query_selector(theme_btn):
                    await self._click(theme_btn, "Update Themes Button")
                    await self.page.wait_for_load_state("networkidle")
                    self.logger.info("Theme updates triggered.")
            else:
                 self.logger.info("No theme updates needed.")

            return True
        except Exception as e:
            self.logger.error(f"Update trigger failed: {e}")
            return False

import json
import os
from typing import Dict, Any

CONFIG_ENV_VAR = "WP_AUTOGUARD_CONFIG"
ADMIN_PASS_ENV_VAR = "WP_AUTOGUARD_ADMIN_PASS"
HEADLESS_ENV_VAR = "WP_AUTOGUARD_HEADLESS"


def default_config_path() -> str:
    """Config lives outside the repo by default; env var overrides."""
    override = os.environ.get(CONFIG_ENV_VAR)
    if override:
        return override
    return os.path.join(
        os.path.expanduser("~"), ".config", "python-toolbox",
        "wp_autoguard_config.json",
    )


class WPAutoGuardConfig:
    def __init__(self, config_path: str = None):
        self.config_path = config_path or default_config_path()
        self.config: Dict[str, Any] = {
            "site_url": "",
            "site_path": ".",  # Local path to WordPress root (for CLI)
            "strategy": "cli",  # 'cli' or 'browser'
            "wp_cli_path": "wp",
            "admin_user": "",
            # Never persisted to JSON. Supplied via WP_AUTOGUARD_ADMIN_PASS
            # or held in memory only for the current process (GUI entry).
            "admin_pass": "",
            "urls_to_check": ["/"],
            "visual_threshold": 0.05,
            "backup_plugin": "updraftplus",
            "headless": False,
            "run_base_dir": "snapshots",
        }
        self.load()

    def load(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r') as f:
                    loaded = json.load(f)
                # A password found in the file is ignored, never used or
                # re-saved: secrets come from the environment only.
                loaded.pop("admin_pass", None)
                self.config.update(loaded)
            except Exception as e:
                print(f"Error loading config: {e}")
        env_pass = os.environ.get(ADMIN_PASS_ENV_VAR)
        if env_pass is not None:
            self.config["admin_pass"] = env_pass
        env_headless = os.environ.get(HEADLESS_ENV_VAR)
        if env_headless is not None:
            self.config["headless"] = env_headless.strip().lower() in (
                "1", "true", "yes", "on")

    def save(self):
        try:
            parent = os.path.dirname(os.path.abspath(self.config_path))
            os.makedirs(parent, exist_ok=True)
            persisted = {k: v for k, v in self.config.items()
                         if k != "admin_pass"}
            with open(self.config_path, 'w') as f:
                json.dump(persisted, f, indent=4)
            try:
                os.chmod(self.config_path, 0o600)
            except OSError:
                pass
        except Exception as e:
            print(f"Error saving config: {e}")

    def get(self, key: str, default=None):
        return self.config.get(key, default)

    def set(self, key: str, value: Any, save: bool = True):
        self.config[key] = value
        if save:
            self.save()

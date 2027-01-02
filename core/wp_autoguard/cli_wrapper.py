import json
import logging
import os
import shutil
import subprocess
from datetime import datetime, timezone

# Resolved paths that must never be treated as a WordPress root for
# backup/restore: restoring syncs (and prunes) the tree, so a wrong
# target here would be destructive.
_DANGEROUS_PATHS = {
    "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib64",
    "/opt", "/proc", "/root", "/sbin", "/srv", "/sys", "/usr", "/var",
    "/var/www", "/tmp",
}


def validate_wp_root(site_path: str):
    """Return the resolved Path-like string if site_path is a WP root.

    Refuses dangerous resolved paths and anything that does not look
    like a WordPress install (wp-config.php + wp-includes/version.php).
    Returns None when invalid.
    """
    if not site_path:
        return None
    resolved = os.path.realpath(os.path.expanduser(str(site_path)))
    if resolved in _DANGEROUS_PATHS:
        return None
    if resolved == os.path.realpath(os.path.expanduser("~")):
        return None
    if not os.path.isdir(resolved):
        return None
    if not os.path.isfile(os.path.join(resolved, "wp-config.php")):
        return None
    if not os.path.isfile(
            os.path.join(resolved, "wp-includes", "version.php")):
        return None
    return resolved


def _is_within(child: str, parent: str) -> bool:
    child = os.path.realpath(child)
    parent = os.path.realpath(parent)
    return child == parent or child.startswith(parent + os.sep)


class CLIWrapper:
    def __init__(self, wp_path: str = "wp"):
        self.wp_path = wp_path
        self.logger = logging.getLogger("WPAutoGuard.CLI")

    def run_command(self, args: list, cwd: str = None) -> tuple[bool, str]:
        """Runs a WP-CLI command."""
        cmd = [self.wp_path] + list(args)
        # WP-CLI refuses to run as root without this; harmless otherwise
        # only when actually root, so add it only then.
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            cmd.append("--allow-root")
        try:
            result = subprocess.run(
                cmd,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace'
            )
            if result.returncode == 0:
                self.logger.info(f"Command success: {' '.join(cmd)}")
                return True, result.stdout
            else:
                self.logger.error(
                    f"Command failed: {' '.join(cmd)}\nError: {result.stderr}")
                return False, result.stderr
        except FileNotFoundError:
            return False, "WP-CLI executable not found."
        except Exception as e:
            return False, str(e)

    def check_deps(self) -> bool:
        """Checks if WP-CLI is installed."""
        success, _ = self.run_command(["--version"])
        return success

    def update_core(self, site_path: str) -> bool:
        """Updates WordPress Core."""
        success, _ = self.run_command(["core", "update"], cwd=site_path)
        return success

    def update_plugins(self, site_path: str) -> bool:
        """Updates all plugins."""
        success, _ = self.run_command(
            ["plugin", "update", "--all"], cwd=site_path)
        return success

    # -- backup / restore -------------------------------------------------

    def _record_versions(self, site_path: str):
        """Core/plugin/theme versions, or None if core cannot be read."""
        ok, core = self.run_command(["core", "version"], cwd=site_path)
        if not ok or not core.strip():
            return None
        versions = {"core": core.strip(), "plugins": [], "themes": []}
        for key, args in (("plugins", ["plugin", "list", "--format=json"]),
                          ("themes", ["theme", "list", "--format=json"])):
            ok, out = self.run_command(args, cwd=site_path)
            if not ok:
                self.logger.error(f"Could not record {key} versions.")
                return None
            try:
                versions[key] = json.loads(out) if out.strip() else []
            except ValueError:
                self.logger.error(f"Unparseable {key} version list.")
                return None
        return versions

    def create_backup(self, site_path: str, backup_dir: str = None) -> bool:
        """Restorable pre-update snapshot outside the web root.

        Writes <backup_dir>/database.sql, <backup_dir>/files/ (full site
        file snapshot) and <backup_dir>/manifest.json (recorded core /
        plugin / theme versions). Returns True only when every piece is
        present and non-empty, so callers can fail closed: no verified
        backup, no update. There is deliberately no fallback that drops
        a DB dump inside the (web-accessible) site root.
        """
        site = validate_wp_root(site_path)
        if site is None:
            self.logger.error(
                f"Refusing backup: {site_path!r} is not a safe WP root.")
            return False
        if not backup_dir:
            self.logger.error(
                "Refusing backup: no backup_dir given (backups are never "
                "written inside the web root).")
            return False
        backup = os.path.realpath(os.path.expanduser(str(backup_dir)))
        if _is_within(backup, site) or _is_within(site, backup):
            self.logger.error(
                "Refusing backup: backup dir must be outside the web root "
                "and must not contain it.")
            return False
        try:
            os.makedirs(backup, exist_ok=True)
            versions = self._record_versions(site)
            if versions is None:
                return False
            db_path = os.path.join(backup, "database.sql")
            ok, _ = self.run_command(["db", "export", db_path], cwd=site)
            if not ok or not os.path.isfile(db_path) \
                    or os.path.getsize(db_path) == 0:
                self.logger.error("DB export failed or empty.")
                return False
            files_dir = os.path.join(backup, "files")
            if os.path.exists(files_dir):
                self.logger.error("Backup files dir already exists; "
                                  "refusing to overwrite a snapshot.")
                return False
            shutil.copytree(site, files_dir, symlinks=True)
            manifest = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "site_path": site,
                "versions": versions,
            }
            with open(os.path.join(backup, "manifest.json"), "w",
                      encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)
            # Verify the snapshot is actually restorable before any update.
            if not os.path.isfile(os.path.join(files_dir, "wp-config.php")):
                self.logger.error("Backup verification failed: no wp-config.")
                return False
            self.logger.info(f"Verified restorable backup at {backup} "
                             f"(core {versions['core']}).")
            return True
        except Exception as e:
            self.logger.error(f"Backup failed: {e}")
            return False

    def restore_backup(self, site_path: str, backup_dir: str) -> bool:
        """Roll the site back to a snapshot made by create_backup().

        Syncs files back (restoring changed/deleted files and removing
        files the update added), imports the DB, then verifies the core
        version matches the manifest. Only ever operates inside a
        validated WP root whose path matches the backup manifest.
        """
        site = validate_wp_root(site_path)
        if site is None:
            self.logger.error(
                f"Refusing restore: {site_path!r} is not a safe WP root.")
            return False
        if not backup_dir:
            return False
        backup = os.path.realpath(os.path.expanduser(str(backup_dir)))
        if _is_within(backup, site) or _is_within(site, backup):
            self.logger.error("Refusing restore: backup inside web root.")
            return False
        files_dir = os.path.join(backup, "files")
        db_path = os.path.join(backup, "database.sql")
        manifest_path = os.path.join(backup, "manifest.json")
        if not (os.path.isdir(files_dir) and os.path.isfile(db_path)
                and os.path.getsize(db_path) > 0
                and os.path.isfile(manifest_path)):
            self.logger.error("Refusing restore: incomplete backup.")
            return False
        try:
            with open(manifest_path, encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception as e:
            self.logger.error(f"Refusing restore: bad manifest: {e}")
            return False
        if not isinstance(manifest, dict):
            self.logger.error("Refusing restore: manifest must be a JSON object.")
            return False
        manifest_site = manifest.get("site_path")
        if not isinstance(manifest_site, str) or not manifest_site:
            self.logger.error("Refusing restore: manifest missing valid site_path.")
            return False
        if os.path.realpath(manifest_site) != site:
            self.logger.error(
                "Refusing restore: backup was taken from a different "
                "site path than the restore target.")
            return False
        try:
            self._sync_tree(files_dir, site)
            ok, _ = self.run_command(["db", "import", db_path], cwd=site)
            if not ok:
                self.logger.error("Rollback DB import failed.")
                return False
            ok, core = self.run_command(["core", "version"], cwd=site)
            expected = manifest.get("versions", {}).get("core")
            if not ok or (expected and core.strip() != expected):
                self.logger.error(
                    f"Rollback verification failed: core is "
                    f"{core.strip()!r}, expected {expected!r}.")
                return False
            ok, _ = self.run_command(["core", "is-installed"], cwd=site)
            if not ok:
                self.logger.error("Rollback verification: not installed.")
                return False
            self.logger.info(f"Rollback complete; core back to {expected}.")
            return True
        except Exception as e:
            self.logger.error(f"Restore failed: {e}")
            return False

    @classmethod
    def _sync_tree(cls, src: str, dst: str):
        """Make dst match src. Caller must have validated dst as a WP root
        and src as its own backup; entries only in dst are removed so
        files added by a failed update do not survive rollback."""
        os.makedirs(dst, exist_ok=True)
        src_names = set(os.listdir(src))
        for name in os.listdir(dst):
            if name not in src_names:
                target = os.path.join(dst, name)
                if os.path.islink(target) or os.path.isfile(target):
                    os.unlink(target)
                elif os.path.isdir(target):
                    shutil.rmtree(target)
        for name in src_names:
            s = os.path.join(src, name)
            d = os.path.join(dst, name)
            if os.path.islink(s):
                if os.path.lexists(d):
                    if os.path.isdir(d) and not os.path.islink(d):
                        shutil.rmtree(d)
                    else:
                        os.unlink(d)
                os.symlink(os.readlink(s), d)
            elif os.path.isdir(s):
                if os.path.islink(d) or (os.path.exists(d)
                                         and not os.path.isdir(d)):
                    os.unlink(d)
                cls._sync_tree(s, d)
            else:
                if os.path.islink(d):
                    os.unlink(d)
                elif os.path.isdir(d):
                    shutil.rmtree(d)
                shutil.copy2(s, d)

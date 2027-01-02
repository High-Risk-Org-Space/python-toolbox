"""Config secret handling + mocked orchestrator backup/rollback paths."""
import asyncio
import json
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core.wp_autoguard.browser_bot import BrowserBot
from core.wp_autoguard.cli_wrapper import CLIWrapper, validate_wp_root
from core.wp_autoguard.config import WPAutoGuardConfig
from core.wp_autoguard.orchestrator import Orchestrator


# -- config ---------------------------------------------------------------

def test_admin_pass_never_persisted(tmp_path, monkeypatch):
    monkeypatch.delenv("WP_AUTOGUARD_ADMIN_PASS", raising=False)
    path = tmp_path / "cfg.json"
    cfg = WPAutoGuardConfig(str(path))
    cfg.set("admin_pass", "throwaway-secret-value")
    cfg.set("site_url", "http://localhost:8080")
    on_disk = path.read_text()
    assert "throwaway-secret-value" not in on_disk
    assert "admin_pass" not in json.loads(on_disk)
    # Still available in memory for the current process.
    assert cfg.get("admin_pass") == "throwaway-secret-value"


def test_admin_pass_from_env_and_file_value_ignored(tmp_path, monkeypatch):
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps(
        {"admin_pass": "stale-file-value", "site_url": "http://x"}))
    monkeypatch.setenv("WP_AUTOGUARD_ADMIN_PASS", "env-value")
    cfg = WPAutoGuardConfig(str(path))
    assert cfg.get("admin_pass") == "env-value"
    cfg.save()
    assert "env-value" not in path.read_text()
    assert "stale-file-value" not in path.read_text()

    monkeypatch.delenv("WP_AUTOGUARD_ADMIN_PASS")
    cfg2 = WPAutoGuardConfig(str(path))
    assert cfg2.get("admin_pass") == ""


def test_config_path_env_override(tmp_path, monkeypatch):
    target = tmp_path / "elsewhere" / "cfg.json"
    monkeypatch.setenv("WP_AUTOGUARD_CONFIG", str(target))
    cfg = WPAutoGuardConfig()
    assert cfg.config_path == str(target)
    cfg.save()
    assert target.exists()


def test_headless_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("WP_AUTOGUARD_HEADLESS", "true")
    cfg = WPAutoGuardConfig(str(tmp_path / "cfg.json"))
    assert cfg.get("headless") is True
    bot = BrowserBot("", "", "", headless=cfg.get("headless"))
    assert bot.headless is True
    assert BrowserBot("", "", "").headless is False


# -- backup / restore safety ----------------------------------------------

def _fake_wp_root(tmp_path):
    site = tmp_path / "site"
    (site / "wp-includes").mkdir(parents=True)
    (site / "wp-config.php").write_text("<?php // config")
    (site / "wp-includes" / "version.php").write_text("<?php $wp_version='1';")
    (site / "index.php").write_text("v1")
    return site


def test_validate_wp_root_refuses_dangerous_and_non_wp(tmp_path):
    assert validate_wp_root("/") is None
    assert validate_wp_root("/etc") is None
    assert validate_wp_root(str(tmp_path)) is None  # no wp-config
    assert validate_wp_root(str(_fake_wp_root(tmp_path))) is not None


def test_backup_refuses_inside_web_root(tmp_path):
    site = _fake_wp_root(tmp_path)
    cli = CLIWrapper("wp")
    assert cli.create_backup(str(site), str(site / "backup")) is False
    assert cli.create_backup(str(site), None) is False


def test_backup_and_restore_roundtrip(tmp_path):
    site = _fake_wp_root(tmp_path)
    backup = tmp_path / "run" / "backup"
    cli = CLIWrapper("wp")

    def fake_run(args, cwd=None):
        if args[:2] == ["core", "version"]:
            # Report the version currently on disk.
            text = (site / "index.php").read_text()
            return True, "1.0\n" if text == "v1" else "2.0\n"
        if args[:2] == ["plugin", "list"]:
            return True, json.dumps(
                [{"name": "demo", "version": "1.0", "status": "active"}])
        if args[:2] == ["theme", "list"]:
            return True, "[]"
        if args[:2] == ["db", "export"]:
            with open(args[2], "w") as f:
                f.write("-- dump v1\n")
            return True, ""
        if args[:2] == ["db", "import"]:
            assert os.path.getsize(args[2]) > 0
            return True, ""
        if args[:2] == ["core", "is-installed"]:
            return True, ""
        raise AssertionError(args)

    with patch.object(cli, "run_command", side_effect=fake_run):
        assert cli.create_backup(str(site), str(backup)) is True
        manifest = json.loads((backup / "manifest.json").read_text())
        assert manifest["versions"]["core"] == "1.0"
        assert (backup / "database.sql").stat().st_size > 0
        assert (backup / "files" / "index.php").read_text() == "v1"

        # Simulate a breaking update: changed + added files.
        (site / "index.php").write_text("v2-broken")
        (site / "wp-content").mkdir()
        (site / "wp-content" / "evil.php").write_text("new")
        assert cli.restore_backup(str(site), str(backup)) is True
        assert (site / "index.php").read_text() == "v1"
        assert not (site / "wp-content").exists()


# -- orchestrator (mocked) --------------------------------------------------

def _make_orchestrator(tmp_path, strategy="cli"):
    site = _fake_wp_root(tmp_path)
    cfg = WPAutoGuardConfig(str(tmp_path / "cfg.json"))
    cfg.config.update({
        "site_url": "http://localhost:8080",
        "site_path": str(site),
        "strategy": strategy,
        "visual_threshold": 0.05,
        "headless": True,
        "run_base_dir": str(tmp_path / "snapshots"),
    })
    orch = Orchestrator(cfg)
    orch.cli = MagicMock()
    orch.cli.check_deps.return_value = True
    orch.cli.create_backup.return_value = True
    orch.cli.update_core.return_value = True
    orch.cli.update_plugins.return_value = True
    orch.cli.restore_backup.return_value = True
    orch.visual = MagicMock()
    orch.visual.capture_snapshot = AsyncMock(return_value=True)
    orch.visual.compare_images.return_value = True
    orch.visual.diff_fraction.return_value = 0.0
    return orch


def _run(orch):
    bot = MagicMock()
    bot.start = AsyncMock(return_value=True)
    bot.stop = AsyncMock()
    bot.events = []
    bot.page = object()
    with patch("core.wp_autoguard.orchestrator.BrowserBot",
               return_value=bot) as bot_cls:
        status = asyncio.run(orch.run())
    return status, bot_cls


def _report(tmp_path):
    reports = list((tmp_path / "snapshots").glob("*/report.md"))
    assert len(reports) == 1
    return reports[0].read_text()


def test_backup_failure_aborts_before_any_update(tmp_path):
    orch = _make_orchestrator(tmp_path)
    orch.cli.create_backup.return_value = False
    status, _ = _run(orch)
    assert status == "FAILED_BACKUP"
    orch.cli.update_core.assert_not_called()
    orch.cli.update_plugins.assert_not_called()
    orch.cli.restore_backup.assert_not_called()
    assert "FAILED_BACKUP" in _report(tmp_path)


def test_happy_path_passes_threshold_to_compare(tmp_path):
    orch = _make_orchestrator(tmp_path)
    status, bot_cls = _run(orch)
    assert status == "SUCCESS"
    # Config visual_threshold must reach compare_images.
    _, kwargs = orch.visual.compare_images.call_args
    args = orch.visual.compare_images.call_args[0]
    assert 0.05 in args or kwargs.get("threshold") == 0.05
    # Headless config reaches the browser bot.
    assert bot_cls.call_args.kwargs.get("headless") is True
    orch.cli.restore_backup.assert_not_called()


def test_verification_failure_triggers_rollback(tmp_path):
    orch = _make_orchestrator(tmp_path)
    orch.visual.compare_images.return_value = False
    orch.visual.diff_fraction.return_value = 0.5
    status, _ = _run(orch)
    assert status == "FAILED_VERIFICATION_ROLLED_BACK"
    orch.cli.restore_backup.assert_called_once()
    assert "FAILED_VERIFICATION_ROLLED_BACK" in _report(tmp_path)


def test_update_failure_triggers_rollback(tmp_path):
    orch = _make_orchestrator(tmp_path)
    orch.cli.update_plugins.return_value = False
    status, _ = _run(orch)
    assert status == "FAILED_UPDATE_ROLLED_BACK"
    orch.cli.restore_backup.assert_called_once()


def test_rollback_failure_has_distinct_status(tmp_path):
    orch = _make_orchestrator(tmp_path)
    orch.visual.compare_images.return_value = False
    orch.cli.restore_backup.return_value = False
    status, _ = _run(orch)
    assert status == "FAILED_VERIFICATION_ROLLBACK_FAILED"
    report = _report(tmp_path)
    assert "FAILED_VERIFICATION_ROLLBACK_FAILED" in report
    assert "rollback FAILED" in report


def test_browser_strategy_refuses_updates(tmp_path):
    orch = _make_orchestrator(tmp_path, strategy="browser")
    status = asyncio.run(orch.run())
    assert status == "REFUSED_BROWSER_STRATEGY_NO_ROLLBACK"
    assert "REFUSED_BROWSER_STRATEGY_NO_ROLLBACK" in _report(tmp_path)


def test_restore_refuses_non_dict_or_missing_site_path_manifest(tmp_path, monkeypatch):
    site = _fake_wp_root(tmp_path)
    backup = tmp_path / "backup"
    (backup / "files").mkdir(parents=True)
    (backup / "files" / "index.php").write_text("v1")
    (backup / "database.sql").write_text("-- dump\n")
    cli = CLIWrapper("wp")

    # Running from inside the WP root must not let an empty/missing site_path
    # resolve via os.path.realpath("") == cwd and match `site`.
    monkeypatch.chdir(site)
    for payload in ([], "not-a-dict", {}, {"site_path": ""}, {"site_path": None}):
        (backup / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")
        with patch.object(cli, "run_command", side_effect=AssertionError("must not run")):
            assert cli.restore_backup(str(site), str(backup)) is False


def test_sync_tree_replaces_destination_symlink_instead_of_overwriting_target(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    (src / "index.php").write_text("restored", encoding="utf-8")

    outside = tmp_path / "outside.txt"
    outside.write_text("untouched", encoding="utf-8")
    link = dst / "index.php"
    os.symlink(outside, link)

    CLIWrapper._sync_tree(str(src), str(dst))

    assert not os.path.islink(link)
    assert link.read_text(encoding="utf-8") == "restored"
    assert outside.read_text(encoding="utf-8") == "untouched"

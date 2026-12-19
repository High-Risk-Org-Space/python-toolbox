"""Focused unit tests for RAR CLI extraction safety in core.unlocker."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

# Allow running via stdlib `python3 -m unittest` even when optional PyYAML is absent.
sys.modules.setdefault("yaml", types.ModuleType("yaml"))

from core.unlocker import RarFormatHandler, _safe_extract_path


_SAFE_UNRAR_LISTING = """\
UNRAR 6.21 freeware      Copyright (c) 1993-2023 Alexander Roshal

Archive: /tmp/archive.rar
Details: RAR 5

        Name: safe/hello.txt
        Type: File
        Size: 5
 Packed size: 5
  Attributes: -rw-r--r--
"""

_SAFE_7Z_LISTING = """\
7-Zip [64] 16.02

Listing archive: /tmp/archive.rar

--
Path = /tmp/archive.rar
Type = Rar5

----------
Path = safe/hello.txt
Folder = -
Size = 5
Attributes = A -rw-r--r--
Symbolic Link =
Hard Link =
"""

_SAFE_LSAR_LISTING = json.dumps(
    {
        "lsarFormatVersion": 2,
        "lsarContents": [
            {
                "XADFileName": "safe/hello.txt",
                "XADIsDirectory": False,
                "XADIsLink": False,
                "XADPosixPermissions": 0o100644,
            }
        ],
    }
)


class TestSafeExtractPath(unittest.TestCase):
    def test_allows_safe_nested_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = _safe_extract_path(base, "sub/file.txt")
            self.assertEqual(target, (base.resolve() / "sub/file.txt"))
            target_bs = _safe_extract_path(base, r"sub\file.txt")
            self.assertEqual(target_bs, (base.resolve() / "sub/file.txt"))

    def test_blocks_traversal_and_special_paths(self) -> None:
        unsafe_paths = [
            "../evil.txt",
            "/etc/passwd",
            "a/../../evil.txt",
            r"..\evil.txt",
            r"a\..\..\evil.txt",
            r"C:\Windows\System32\evil.dll",
            "C:evil.dll",
            r"\\server\share\evil.txt",
            r"\etc\passwd",
            "safe\x00evil.txt",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for path in unsafe_paths:
                with self.subTest(path=path):
                    with self.assertRaises(ValueError):
                        _safe_extract_path(base, path)


class TestRarCliSafety(unittest.TestCase):
    def _run_handler(
        self,
        tmp: Path,
        tool_name: str,
        exe: str,
        passwords: list[str],
        fake_run,
        find_lsar: str | None = "/usr/bin/lsar",
    ) -> tuple[str, str | None]:
        rar_path = tmp / "archive.rar"
        rar_path.write_bytes(b"Rar!\x1a\x07\x00dummy")
        extract_dir = tmp / "extracted"
        handler = RarFormatHandler()

        with (
            patch.dict(sys.modules, {"rarfile": None}),
            patch.object(RarFormatHandler, "_find_cli", return_value=(tool_name, exe)),
            patch.object(RarFormatHandler, "_find_lsar", return_value=find_lsar),
            patch("subprocess.run", side_effect=fake_run),
        ):
            return handler.process(
                source_path=str(rar_path),
                passwords=passwords,
                extract_dir=str(extract_dir),
                check_only=False,
            )

    def test_unrar_encrypted_safe_extract_uses_stdin_not_argv(self) -> None:
        calls: list[tuple[list[str], str]] = []

        def fake_run(cmd, **kwargs):
            pw_in = kwargs.get("input", "")
            calls.append((cmd, pw_in))
            self.assertNotIn("TopSecret", " ".join(cmd))
            if cmd[1] == "t":
                self.assertEqual("-p-" in cmd, pw_in == "")
                return SimpleNamespace(returncode=0 if pw_in == "TopSecret\n" else 11, stdout="", stderr="")
            if cmd[1] == "lt":
                self.assertEqual(pw_in, "TopSecret\n")
                self.assertNotIn("-p-", cmd)
                return SimpleNamespace(returncode=0, stdout=_SAFE_UNRAR_LISTING, stderr="")
            if cmd[1] == "x":
                self.assertEqual(pw_in, "TopSecret\n")
                self.assertIn("-ol-", cmd)
                self.assertNotIn("-p-", cmd)
                dest = Path(cmd[-1])
                (dest / "safe").mkdir(parents=True, exist_ok=True)
                (dest / "safe" / "hello.txt").write_text("ok", encoding="utf-8")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=1, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            status, matched = self._run_handler(
                Path(tmp), "unrar", "/usr/bin/unrar", ["wrong", "TopSecret"], fake_run
            )
            self.assertEqual((status, matched), ("unlocked", "TopSecret"))
            self.assertTrue((Path(tmp) / "extracted" / "safe" / "hello.txt").is_file())
            self.assertTrue(any(c[1] == "x" for c, _ in calls))

    def test_7z_and_7zz_encrypted_safe_extract_use_stdin_not_argv(self) -> None:
        for tool in ("7z", "7zz"):
            with self.subTest(tool=tool):
                calls: list[tuple[list[str], str]] = []

                def fake_run(cmd, **kwargs):
                    pw_in = kwargs.get("input", "")
                    calls.append((cmd, pw_in))
                    self.assertNotIn("SevenSecret", " ".join(cmd))
                    if cmd[1] == "t":
                        self.assertEqual("-p" in cmd, pw_in == "")
                        return SimpleNamespace(returncode=0 if pw_in == "SevenSecret\n" else 2, stdout="", stderr="")
                    if cmd[1] == "l":
                        self.assertIn("-slt", cmd)
                        self.assertNotIn("-p", cmd)
                        self.assertEqual(pw_in, "SevenSecret\n")
                        return SimpleNamespace(returncode=0, stdout=_SAFE_7Z_LISTING, stderr="")
                    if cmd[1] == "x":
                        self.assertNotIn("-p", cmd)
                        self.assertEqual(pw_in, "SevenSecret\n")
                        out_arg = [c for c in cmd if c.startswith("-o")][0][2:]
                        dest = Path(out_arg) / "safe"
                        dest.mkdir(parents=True, exist_ok=True)
                        (dest / "hello.txt").write_text("ok", encoding="utf-8")
                        return SimpleNamespace(returncode=0, stdout="", stderr="")
                    return SimpleNamespace(returncode=1, stdout="", stderr="")

                with tempfile.TemporaryDirectory() as tmp:
                    status, matched = self._run_handler(
                        Path(tmp), tool, f"/usr/bin/{tool}", ["bad", "SevenSecret"], fake_run
                    )
                    self.assertEqual((status, matched), ("unlocked", "SevenSecret"))
                    self.assertTrue((Path(tmp) / "extracted" / "safe" / "hello.txt").is_file())
                    self.assertTrue(any(c[1] == "x" for c, _ in calls))

    def test_unar_unencrypted_safe_extract_uses_lsar_no_password_flag(self) -> None:
        calls: list[tuple[list[str], str]] = []

        def fake_run(cmd, **kwargs):
            pw_in = kwargs.get("input", "")
            calls.append((cmd, pw_in))
            self.assertNotIn("-p", cmd)
            self.assertEqual(pw_in, "")
            if cmd[0].endswith("unar") and "-t" in cmd:
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if cmd[0].endswith("lsar"):
                self.assertIn("-j", cmd)
                return SimpleNamespace(returncode=0, stdout=_SAFE_LSAR_LISTING, stderr="")
            if cmd[0].endswith("unar") and "-f" in cmd:
                out_dir = Path(cmd[cmd.index("-o") + 1])
                (out_dir / "safe").mkdir(parents=True, exist_ok=True)
                (out_dir / "safe" / "hello.txt").write_text("ok", encoding="utf-8")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=1, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            status, matched = self._run_handler(
                Path(tmp), "unar", "/usr/bin/unar", [], fake_run
            )
            self.assertEqual((status, matched), ("unencrypted", None))
            self.assertTrue((Path(tmp) / "extracted" / "safe" / "hello.txt").is_file())
            self.assertTrue(any(c[0].endswith("lsar") for c, _ in calls))

    def test_unar_encrypted_refuses_password_in_argv(self) -> None:
        calls: list[list[str]] = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            self.assertNotIn("NeverLeakMe", " ".join(cmd))
            self.assertNotIn("-p", cmd)
            return SimpleNamespace(returncode=1, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError) as ctx:
                self._run_handler(
                    Path(tmp), "unar", "/usr/bin/unar", ["NeverLeakMe"], fake_run
                )
            self.assertIn("unar", str(ctx.exception))
            self.assertIn("process arguments", str(ctx.exception))
            self.assertEqual(len(calls), 1)

    def test_unar_unencrypted_fails_closed_without_lsar(self) -> None:
        extract_called = False

        def fake_run(cmd, **kwargs):
            nonlocal extract_called
            if "-f" in cmd:
                extract_called = True
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError) as ctx:
                self._run_handler(
                    Path(tmp), "unar", "/usr/bin/unar", [], fake_run, find_lsar=None
                )
            self.assertIn("lsar", str(ctx.exception))
            self.assertFalse(extract_called)

    def test_traversal_rejected_before_extract_runs(self) -> None:
        for member in ("../evil.txt", "/etc/passwd", "a/../../evil.txt", r"..\evil.txt"):
            with self.subTest(member=member):
                extract_called = False
                listing = (
                    "Listing archive: archive.rar\n\n"
                    "----------\n"
                    f"Path = {member}\n"
                    "Folder = -\n"
                    "Attributes = A -rw-r--r--\n"
                )

                def fake_run(cmd, **kwargs):
                    nonlocal extract_called
                    if cmd[1] == "t":
                        return SimpleNamespace(returncode=0, stdout="", stderr="")
                    if cmd[1] == "l":
                        return SimpleNamespace(returncode=0, stdout=listing, stderr="")
                    if cmd[1] == "x":
                        extract_called = True
                        return SimpleNamespace(returncode=0, stdout="", stderr="")
                    return SimpleNamespace(returncode=1, stdout="", stderr="")

                with tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaises(ValueError):
                        self._run_handler(Path(tmp), "7z", "/usr/bin/7z", [], fake_run)
                    self.assertFalse(extract_called)

    def test_symlink_rejected_by_all_cli_parsers(self) -> None:
        unrar_symlink = """\
        Name: evil_link
        Type: Symbolic link
        Target: /etc/passwd
        Attributes: lrwxrwxrwx
"""
        sevenz_symlink = """\
----------
Path = evil_link
Folder = -
Attributes = l lrwxrwxrwx
Symbolic Link = /etc/passwd
"""
        lsar_symlink = json.dumps(
            {
                "lsarFormatVersion": 2,
                "lsarContents": [
                    {
                        "XADFileName": "evil_link",
                        "XADIsLink": True,
                        "XADLinkDestination": "/etc/passwd",
                    }
                ],
            }
        )

        with self.assertRaises(ValueError):
            RarFormatHandler._parse_unrar_listing(unrar_symlink)
        with self.assertRaises(ValueError):
            RarFormatHandler._parse_7z_listing(sevenz_symlink)
        with self.assertRaises(ValueError):
            RarFormatHandler._parse_lsar_listing(lsar_symlink)

    def test_hardlink_and_special_mode_rejected(self) -> None:
        sevenz_hardlink = """\
----------
Path = evil_hardlink
Hard Link = /etc/shadow
"""
        lsar_fifo = json.dumps(
            {
                "lsarFormatVersion": 2,
                "lsarContents": [
                    {
                        "XADFileName": "evil_fifo",
                        "XADIsLink": False,
                        "XADPosixPermissions": 0o010644,
                    }
                ],
            }
        )
        unrar_target = """\
        Name: evil_hard
        Type: File
        Target: /etc/shadow
"""
        with self.assertRaises(ValueError):
            RarFormatHandler._parse_7z_listing(sevenz_hardlink)
        with self.assertRaises(ValueError):
            RarFormatHandler._parse_lsar_listing(lsar_fifo)
        with self.assertRaises(ValueError):
            RarFormatHandler._parse_unrar_listing(unrar_target)

    def test_listing_failure_or_timeout_fails_closed(self) -> None:
        for tool in ("unrar", "7z"):
            with self.subTest(tool=tool):
                extract_called = False

                def fake_run(cmd, **kwargs):
                    nonlocal extract_called
                    if cmd[1] == "t":
                        return SimpleNamespace(returncode=0, stdout="", stderr="")
                    if cmd[1] in ("lt", "l"):
                        return SimpleNamespace(returncode=2, stdout="error", stderr="boom")
                    if cmd[1] == "x":
                        extract_called = True
                        return SimpleNamespace(returncode=0, stdout="", stderr="")
                    return SimpleNamespace(returncode=1, stdout="", stderr="")

                with tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaises(RuntimeError):
                        self._run_handler(Path(tmp), tool, f"/usr/bin/{tool}", [], fake_run)
                    self.assertFalse(extract_called)

        extract_called = False

        def fake_timeout(cmd, **kwargs):
            nonlocal extract_called
            if cmd[1] == "t":
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if cmd[1] == "lt":
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=120)
            if cmd[1] == "x":
                extract_called = True
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                self._run_handler(Path(tmp), "unrar", "/usr/bin/unrar", [], fake_timeout)
            self.assertFalse(extract_called)

    def test_post_extract_symlink_check_removes_and_raises(self) -> None:
        def fake_run(cmd, **kwargs):
            if cmd[1] == "t":
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if cmd[1] == "l":
                return SimpleNamespace(returncode=0, stdout=_SAFE_7Z_LISTING, stderr="")
            if cmd[1] == "x":
                out_arg = [c for c in cmd if c.startswith("-o")][0][2:]
                link_path = Path(out_arg) / "sneaky_link"
                link_path.symlink_to("/etc/passwd")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=1, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError) as ctx:
                self._run_handler(Path(tmp), "7z", "/usr/bin/7z", [], fake_run)
            self.assertIn("symlink", str(ctx.exception))
            self.assertFalse((Path(tmp) / "extracted" / "sneaky_link").exists())


if __name__ == "__main__":
    unittest.main()

"""Unit tests for utils.path_utils helpers."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from utils import path_utils


def test_normalize_path_handles_none_quotes_env_and_user(tmp_path: Path, monkeypatch):
    assert path_utils.normalize_path(None) is None

    target = tmp_path / "file.txt"
    target.write_text("ok", encoding="utf-8")

    assert path_utils.normalize_path(f'  "{target}"  ') == str(target.resolve())
    assert path_utils.normalize_path(f"'{target}'") == str(target.resolve())

    monkeypatch.setenv("PTB_TEST_DIR", str(tmp_path))
    assert path_utils.normalize_path("$PTB_TEST_DIR/file.txt") == str(target.resolve())

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert path_utils.normalize_path("~/file.txt") == str(target.resolve())


def test_iter_files_recursive_non_recursive_and_missing(tmp_path: Path):
    top_file = tmp_path / "top.txt"
    sub_dir = tmp_path / "sub"
    sub_dir.mkdir()
    sub_file = sub_dir / "nested.txt"
    top_file.write_text("a", encoding="utf-8")
    sub_file.write_text("b", encoding="utf-8")

    recursive = {Path(p).resolve() for p in path_utils.iter_files(str(tmp_path), include_subfolders=True)}
    assert recursive == {top_file.resolve(), sub_file.resolve()}

    non_recursive = {Path(p).resolve() for p in path_utils.iter_files(str(tmp_path), include_subfolders=False)}
    assert non_recursive == {top_file.resolve()}

    assert list(path_utils.iter_files(str(tmp_path / "missing"))) == []


def test_open_in_file_explorer_missing_path_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        path_utils.open_in_file_explorer(str(tmp_path / "nope"))


def test_open_in_file_explorer_linux_and_missing_opener(tmp_path: Path, monkeypatch):
    target = tmp_path / "doc.txt"
    target.write_text("x", encoding="utf-8")

    monkeypatch.setattr(path_utils.sys, "platform", "linux")
    popen = MagicMock()
    monkeypatch.setattr(path_utils.subprocess, "Popen", popen)
    monkeypatch.setattr(path_utils.shutil, "which", lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else None)

    path_utils.open_in_file_explorer(str(target))
    popen.assert_called_once_with(["/usr/bin/xdg-open", str(target.resolve())])

    monkeypatch.setattr(path_utils.shutil, "which", lambda _name: None)
    with pytest.raises(RuntimeError, match="xdg-open"):
        path_utils.open_in_file_explorer(str(target))


def test_open_in_file_explorer_darwin(tmp_path: Path, monkeypatch):
    target = tmp_path / "doc.txt"
    target.write_text("x", encoding="utf-8")

    monkeypatch.setattr(path_utils.sys, "platform", "darwin")
    popen = MagicMock()
    monkeypatch.setattr(path_utils.subprocess, "Popen", popen)

    path_utils.open_in_file_explorer(str(target))
    popen.assert_called_once_with(["open", str(target.resolve())])


def test_open_in_file_explorer_windows(tmp_path: Path, monkeypatch):
    target = tmp_path / "doc.txt"
    target.write_text("x", encoding="utf-8")

    monkeypatch.setattr(path_utils.sys, "platform", "win32")
    startfile = MagicMock()
    monkeypatch.setattr(os, "startfile", startfile, raising=False)

    path_utils.open_in_file_explorer(str(target))
    startfile.assert_called_once_with(str(target.resolve()))

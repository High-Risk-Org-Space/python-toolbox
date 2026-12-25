"""Unit tests for utils.scope_validator boundary and error handling."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from utils.scope_validator import is_within_scope, validate_operation


def test_is_within_scope_accepts_root_and_nested_children(tmp_path: Path):
    scope = tmp_path / "workspace"
    nested = scope / "sub" / "file.txt"
    nested.parent.mkdir(parents=True)
    nested.write_text("ok", encoding="utf-8")

    assert is_within_scope(scope, scope) is True
    assert is_within_scope(nested, scope) is True
    assert is_within_scope(str(nested), str(scope)) is True


def test_is_within_scope_blocks_sibling_prefix_traversal_and_symlink_escape(tmp_path: Path):
    scope = tmp_path / "scope"
    sibling = tmp_path / "scope_evil"
    scope.mkdir()
    sibling.mkdir()
    outside = sibling / "secret.txt"
    outside.write_text("secret", encoding="utf-8")

    # Sibling directory with matching prefix must not match
    assert is_within_scope(outside, scope) is False

    # Parent traversal must not escape scope
    traversal = scope / ".." / "scope_evil" / "secret.txt"
    assert is_within_scope(traversal, scope) is False

    # Symlink inside scope pointing outside scope must be rejected
    escape_link = scope / "link.txt"
    os.symlink(outside, escape_link)
    assert is_within_scope(escape_link, scope) is False


def test_is_within_scope_handles_invalid_types_safely(tmp_path: Path):
    assert is_within_scope(None, tmp_path) is False
    assert is_within_scope(tmp_path, None) is False
    assert is_within_scope(123, tmp_path) is False


def test_validate_operation_raises_on_out_of_scope_or_none(tmp_path: Path):
    scope = tmp_path / "allowed"
    scope.mkdir()
    inside = scope / "ok.txt"

    validate_operation(inside, scope, "write")

    with pytest.raises(ValueError, match="SECURITY: delete blocked"):
        validate_operation(tmp_path / "outside.txt", scope, "delete")

    with pytest.raises(ValueError, match="SECURITY: read blocked"):
        validate_operation(None, scope, "read")

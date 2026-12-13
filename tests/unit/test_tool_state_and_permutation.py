"""Unit tests for ToolStateManager and permutation input scrambling."""

from __future__ import annotations

from pathlib import Path

from standalone.permutation import generate_permutations, scramble_input_string
from utils.tool_state import ToolStateManager


def test_tool_state_save_load_and_reset(tmp_path: Path):
    state_file = tmp_path / ".toolbox_state.json"
    mgr = ToolStateManager(state_path=str(state_file))

    assert mgr.load_tool_state("pdf_unlocker") == {}

    mgr.save_tool_state("pdf_unlocker", {"target_entry": "/tmp/pdfs", "recursive_var": True})
    mgr.save_tool_state("permutation", {"input_entry": "x9q2a", "count_entry": "25"})

    assert mgr.load_tool_state("pdf_unlocker") == {
        "target_entry": "/tmp/pdfs",
        "recursive_var": True,
    }
    assert mgr.load_tool_state("permutation") == {
        "input_entry": "x9q2a",
        "count_entry": "25",
    }

    # Resetting one tool leaves other tools intact
    mgr.reset_tool_state("pdf_unlocker")
    assert mgr.load_tool_state("pdf_unlocker") == {}
    assert mgr.load_tool_state("permutation") == {
        "input_entry": "x9q2a",
        "count_entry": "25",
    }


def test_tool_state_handles_corrupt_json(tmp_path: Path):
    state_file = tmp_path / ".toolbox_state.json"
    state_file.write_text("{not valid json", encoding="utf-8")
    mgr = ToolStateManager(state_path=str(state_file))
    assert mgr.load_tool_state("any_tool") == {}


def test_scramble_input_string_functional_equivalence_and_obfuscation():
    original = "mysecretphrase123!"
    scrambled = scramble_input_string(original)

    # Identical unique character set, deduplicated
    assert set(scrambled) == set(original)
    assert len(scrambled) == len(set(original))
    assert scrambled != "".join(dict.fromkeys(original))

    # Permutations from scrambled input use the exact same character pool
    perms_orig = generate_permutations(original, count=5)
    perms_scram = generate_permutations(scrambled, count=5)
    assert all(set(p) == set(original) and len(p) == len(set(original)) for p in perms_orig)
    assert all(set(p) == set(original) and len(p) == len(set(original)) for p in perms_scram)


def test_scramble_input_string_edge_cases():
    assert scramble_input_string("") == ""
    assert scramble_input_string("a") == "a"
    assert scramble_input_string("aaaa") == "a"


def test_generate_permutations_with_scramble_flag():
    out = generate_permutations("abcdefghij", count=3, scramble_input=True)
    assert len(out) == 4
    assert out[0].startswith("[Scrambled Input] ")
    scrambled = out[0].removeprefix("[Scrambled Input] ")
    assert set(scrambled) == set("abcdefghij")

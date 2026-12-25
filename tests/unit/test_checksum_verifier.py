"""Unit tests for edge cases in utils.checksum_verifier."""

import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest

from utils.checksum_verifier import SUPPORTED_ALGORITHMS, compute_checksums, verify_checksum


def test_compute_checksums_multi_chunk_matches_hashlib(tmp_path: Path):
    payload = (b"0123456789abcdef" * 5000) + b"tail"  # > 65536 bytes
    target = tmp_path / "large.bin"
    target.write_bytes(payload)

    digests = compute_checksums(str(target), algorithms=[" MD5 ", "SHA1", "sha256", "Sha512"])
    assert set(digests.keys()) == set(SUPPORTED_ALGORITHMS)
    for algo in SUPPORTED_ALGORITHMS:
        assert digests[algo] == hashlib.new(algo, payload).hexdigest()


def test_compute_checksums_empty_algorithms_skips_read(tmp_path: Path):
    target = tmp_path / "file.bin"
    target.write_bytes(b"data")

    with patch("builtins.open", side_effect=AssertionError("should not open file")):
        assert compute_checksums(str(target), algorithms=[]) == {}


def test_compute_checksums_validation_errors(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        compute_checksums(str(tmp_path / "missing.bin"))

    with pytest.raises(FileNotFoundError):
        compute_checksums(str(tmp_path))

    target = tmp_path / "file.bin"
    target.write_bytes(b"data")
    with pytest.raises(ValueError, match="Unsupported algorithm"):
        compute_checksums(str(target), algorithms=["blake2b"])


@pytest.mark.parametrize("algo", SUPPORTED_ALGORITHMS)
def test_verify_checksum_autodetects_algorithm_and_normalizes_case(tmp_path: Path, algo: str):
    payload = b"checksum-autodetect"
    target = tmp_path / "sample.bin"
    target.write_bytes(payload)
    expected = hashlib.new(algo, payload).hexdigest()

    res = verify_checksum(str(target), expected_hash=f"  {expected.upper()}  ")
    assert res.algorithm == algo
    assert res.actual_digest == expected
    assert res.expected_digest == expected
    assert res.matched is True

    wrong = "0" * len(expected)
    mismatch = verify_checksum(str(target), expected_hash=wrong)
    assert mismatch.algorithm == algo
    assert mismatch.matched is False


def test_verify_checksum_whitespace_algorithm_treated_as_omitted(tmp_path: Path):
    payload = b"whitespace-algo"
    f1 = tmp_path / "a.bin"
    f2 = tmp_path / "b.bin"
    f1.write_bytes(payload)
    f2.write_bytes(payload)

    md5_digest = hashlib.md5(payload).hexdigest()
    res_hash = verify_checksum(str(f1), expected_hash=md5_digest, algorithm="   ")
    assert res_hash.algorithm == "md5"
    assert res_hash.matched is True

    res_file = verify_checksum(str(f1), compare_file_path=str(f2), algorithm="  \t ")
    assert res_file.algorithm == "sha256"
    assert res_file.matched is True


def test_verify_checksum_compare_file_mismatch_and_explicit_algo(tmp_path: Path):
    f1 = tmp_path / "a.bin"
    f2 = tmp_path / "b.bin"
    f1.write_bytes(b"alpha")
    f2.write_bytes(b"beta")

    res = verify_checksum(str(f1), compare_file_path=str(f2), algorithm=" SHA1 ")
    assert res.algorithm == "sha1"
    assert res.matched is False
    assert res.actual_digest == hashlib.sha1(b"alpha").hexdigest()
    assert res.expected_digest == hashlib.sha1(b"beta").hexdigest()


@pytest.mark.parametrize("bad_hash", [None, "", "   "])
def test_verify_checksum_requires_hash_or_compare_file(tmp_path: Path, bad_hash):
    target = tmp_path / "file.bin"
    target.write_bytes(b"content")

    with pytest.raises(ValueError, match="expected hash"):
        verify_checksum(str(target), expected_hash=bad_hash)

"""Compute and verify cryptographic file checksums (MD5, SHA-1, SHA-256, SHA-512)."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Dict, Iterable, Optional

from utils.tool_registry import register_tool

SUPPORTED_ALGORITHMS = ("md5", "sha1", "sha256", "sha512")
_DIGEST_LENGTH_MAP = {
    32: "md5",
    40: "sha1",
    64: "sha256",
    128: "sha512",
}


@dataclass
class ChecksumVerificationResult:
    """Result of comparing a file's digest against an expected hash or second file."""

    file_path: str
    algorithm: str
    actual_digest: str
    expected_digest: str
    matched: bool


def compute_checksums(
    file_path: str,
    algorithms: Iterable[str] = SUPPORTED_ALGORITHMS,
) -> Dict[str, str]:
    """Compute one or more hex digests for a file in a single streaming pass."""
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    algos = [a.lower().strip() for a in algorithms]
    for algo in algos:
        if algo not in SUPPORTED_ALGORITHMS:
            raise ValueError(f"Unsupported algorithm: {algo}")

    if not algos:
        return {}

    hashers = {algo: hashlib.new(algo) for algo in algos}
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            for h in hashers.values():
                h.update(chunk)

    return {algo: h.hexdigest() for algo, h in hashers.items()}


@register_tool(
    name="checksum_verifier",
    category="File Management",
    description="Compute MD5/SHA-1/SHA-256/SHA-512 digests and verify against an expected hash or file.",
    label="Checksum Verifier",
)
def verify_checksum(
    file_path: str,
    expected_hash: Optional[str] = None,
    compare_file_path: Optional[str] = None,
    algorithm: Optional[str] = None,
) -> ChecksumVerificationResult:
    """Verify a file against an expected hex digest or another file."""
    algo_override = algorithm.strip().lower() if algorithm else ""

    if compare_file_path:
        algo = algo_override or "sha256"
        actual = compute_checksums(file_path, [algo])[algo]
        expected = compute_checksums(compare_file_path, [algo])[algo]
        return ChecksumVerificationResult(
            file_path=file_path,
            algorithm=algo,
            actual_digest=actual,
            expected_digest=expected,
            matched=(actual == expected),
        )

    if not expected_hash or not expected_hash.strip():
        raise ValueError("Provide an expected hash or a comparison file.")

    cleaned = expected_hash.strip().lower()
    algo = algo_override or _DIGEST_LENGTH_MAP.get(len(cleaned), "sha256")
    actual = compute_checksums(file_path, [algo])[algo]
    return ChecksumVerificationResult(
        file_path=file_path,
        algorithm=algo,
        actual_digest=actual,
        expected_digest=cleaned,
        matched=(actual == cleaned),
    )

"""Generate asymmetric key pairs in standard formats (Ed25519, ECDSA, RSA)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa

from utils.tool_registry import register_tool

ALGORITHMS = ("ed25519", "ecdsa-p256", "ecdsa-p384", "rsa-3072", "rsa-4096")
PRIVATE_FORMATS = ("openssh", "pkcs8")
DEFAULT_ALGORITHM = "ed25519"


@dataclass(frozen=True)
class KeyPair:
    """A generated key pair, serialized to text."""

    algorithm: str
    private_key: str  # PEM text
    public_key: str  # single-line OpenSSH public key (authorized_keys format)
    public_pem: str  # SubjectPublicKeyInfo PEM


def _generate(algorithm: str):
    if algorithm == "ed25519":
        return ed25519.Ed25519PrivateKey.generate()
    if algorithm == "ecdsa-p256":
        return ec.generate_private_key(ec.SECP256R1())
    if algorithm == "ecdsa-p384":
        return ec.generate_private_key(ec.SECP384R1())
    if algorithm.startswith("rsa-"):
        return rsa.generate_private_key(public_exponent=65537, key_size=int(algorithm[4:]))
    raise ValueError(f"Unsupported algorithm: {algorithm}")


@register_tool(
    name="key_pair_generator",
    category="Security",
    description="Generate Ed25519, ECDSA, or RSA key pairs in OpenSSH and PEM formats.",
    label="Key Pair Generator",
)
def generate_key_pair(
    algorithm: str = DEFAULT_ALGORITHM,
    private_format: str = "openssh",
    passphrase: str = "",
    comment: str = "",
) -> KeyPair:
    """Generate a key pair using the OS CSPRNG.

    Args:
        algorithm: One of ``ALGORITHMS``.
        private_format: ``"openssh"`` (``-----BEGIN OPENSSH PRIVATE KEY-----``)
            or ``"pkcs8"`` (``-----BEGIN PRIVATE KEY-----``).
        passphrase: Optional passphrase that encrypts the private key.
        comment: Optional label appended to the OpenSSH public key line.

    Raises:
        ValueError: On an unknown algorithm/format or a comment with whitespace
            control characters.
    """
    if private_format not in PRIVATE_FORMATS:
        raise ValueError(f"Unsupported private key format: {private_format}")
    if any(c in comment for c in "\r\n\0"):
        raise ValueError("comment must be a single line")

    key = _generate(algorithm)
    encryption = (
        serialization.BestAvailableEncryption(passphrase.encode("utf-8"))
        if passphrase
        else serialization.NoEncryption()
    )
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.OpenSSH if private_format == "openssh" else serialization.PrivateFormat.PKCS8,
        encryption,
    ).decode("ascii")

    public = key.public_key()
    public_line = public.public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
    ).decode("ascii")
    if comment.strip():
        public_line = f"{public_line} {comment.strip()}"
    public_pem = public.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode("ascii")
    return KeyPair(algorithm, private_pem, public_line, public_pem)


def save_key_pair(pair: KeyPair, private_path: str | os.PathLike, overwrite: bool = False) -> tuple[Path, Path]:
    """Write ``private_path`` (mode 0600) and ``private_path + '.pub'``.

    Refuses to replace existing files unless ``overwrite`` is true.
    """
    priv = Path(private_path)
    pub = priv.with_name(priv.name + ".pub")
    if not overwrite:
        for p in (priv, pub):
            if p.exists():
                raise FileExistsError(f"{p} already exists")
    priv.parent.mkdir(parents=True, exist_ok=True)

    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(priv, flags, 0o600)
    with os.fdopen(fd, "w", encoding="ascii", newline="\n") as f:
        f.write(pair.private_key)
    os.chmod(priv, 0o600)  # also tightens a pre-existing file when overwriting
    pub.write_text(pair.public_key + "\n", encoding="ascii")
    return priv, pub


def public_key_fingerprint(public_line: str) -> str:
    """Return the ``SHA256:...`` fingerprint of an OpenSSH public key line."""
    import base64
    import hashlib

    blob = base64.b64decode(public_line.split()[1])
    digest = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return f"SHA256:{digest}"

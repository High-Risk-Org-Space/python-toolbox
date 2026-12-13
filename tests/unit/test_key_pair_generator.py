import os
import stat
import subprocess
import shutil

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa

from utils.key_pair_generator import (
    ALGORITHMS,
    generate_key_pair,
    public_key_fingerprint,
    save_key_pair,
)


def test_default_is_ed25519_openssh():
    pair = generate_key_pair(comment="me@host")
    assert pair.private_key.startswith("-----BEGIN OPENSSH PRIVATE KEY-----")
    assert pair.public_key.startswith("ssh-ed25519 ") and pair.public_key.endswith(" me@host")
    key = serialization.load_ssh_private_key(pair.private_key.encode(), password=None)
    assert isinstance(key, ed25519.Ed25519PrivateKey)


def test_pkcs8_with_passphrase_roundtrip():
    pair = generate_key_pair(private_format="pkcs8", passphrase="s3cret")
    assert pair.private_key.startswith("-----BEGIN ENCRYPTED PRIVATE KEY-----")
    with pytest.raises(TypeError):
        serialization.load_pem_private_key(pair.private_key.encode(), password=None)
    key = serialization.load_pem_private_key(pair.private_key.encode(), password=b"s3cret")
    assert isinstance(key, ed25519.Ed25519PrivateKey)
    assert pair.public_pem.startswith("-----BEGIN PUBLIC KEY-----")


@pytest.mark.parametrize(
    "algorithm,cls,prefix",
    [
        ("ecdsa-p256", ec.EllipticCurvePrivateKey, "ecdsa-sha2-nistp256 "),
        ("ecdsa-p384", ec.EllipticCurvePrivateKey, "ecdsa-sha2-nistp384 "),
        ("rsa-3072", rsa.RSAPrivateKey, "ssh-rsa "),
    ],
)
def test_other_algorithms(algorithm, cls, prefix):
    assert algorithm in ALGORITHMS
    pair = generate_key_pair(algorithm)
    assert pair.public_key.startswith(prefix)
    assert isinstance(serialization.load_ssh_private_key(pair.private_key.encode(), None), cls)


def test_keys_are_unique():
    assert generate_key_pair().public_key != generate_key_pair().public_key


@pytest.mark.parametrize(
    "kwargs", [{"algorithm": "dsa"}, {"private_format": "der"}, {"comment": "a\nb"}]
)
def test_rejects_bad_input(kwargs):
    with pytest.raises(ValueError):
        generate_key_pair(**kwargs)


def test_save_permissions_and_no_clobber(tmp_path):
    pair = generate_key_pair()
    priv, pub = save_key_pair(pair, tmp_path / "sub" / "id_ed25519")
    assert pub.name == "id_ed25519.pub"
    if os.name != "nt":
        assert stat.S_IMODE(priv.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        save_key_pair(pair, priv)
    save_key_pair(generate_key_pair(), priv, overwrite=True)


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen not installed")
def test_ssh_keygen_accepts_output(tmp_path):
    pair = generate_key_pair(comment="t")
    priv, pub = save_key_pair(pair, tmp_path / "k")
    out = subprocess.run(["ssh-keygen", "-y", "-f", str(priv)], capture_output=True, text=True, check=True)
    assert out.stdout.split()[:2] == pair.public_key.split()[:2]
    fp = subprocess.run(["ssh-keygen", "-lf", str(pub)], capture_output=True, text=True, check=True).stdout
    assert public_key_fingerprint(pair.public_key) in fp

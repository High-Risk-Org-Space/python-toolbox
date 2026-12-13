import base64
import re

import pytest

from utils.api_key_generator import generate_api_key


def _decoded_length(token):
    return len(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)))


def test_default_key_is_256_bit_url_safe():
    key = generate_api_key()
    assert re.fullmatch(r"[A-Za-z0-9_-]+", key)
    assert _decoded_length(key) == 32


def test_prefix_and_custom_length():
    key = generate_api_key(prefix="sk", num_bytes=48)
    assert key.startswith("sk_")
    assert _decoded_length(key[len("sk_"):]) == 48


def test_keys_are_unique():
    assert len({generate_api_key() for _ in range(1000)}) == 1000


@pytest.mark.parametrize("kwargs", [{"num_bytes": 15}, {"prefix": "bad prefix"}, {"prefix": "é"}])
def test_rejects_weak_or_unsafe_input(kwargs):
    with pytest.raises(ValueError):
        generate_api_key(**kwargs)

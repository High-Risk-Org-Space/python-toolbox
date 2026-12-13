"""Generate cryptographically strong API keys."""

from __future__ import annotations

import secrets

from utils.tool_registry import register_tool

MIN_KEY_BYTES = 16
DEFAULT_KEY_BYTES = 32


@register_tool(
    name="api_key_generator",
    category="Security",
    description="Generate cryptographically strong API keys.",
    label="API Key Generator",
)
def generate_api_key(prefix: str = "", num_bytes: int = DEFAULT_KEY_BYTES) -> str:
    """Return a random URL-safe API key drawn from the OS CSPRNG.

    Args:
        prefix: Optional label such as ``"sk"``, joined to the key with ``_``.
            It identifies the key's purpose and adds no entropy.
        num_bytes: Bytes of randomness (default 32, i.e. 256 bits). The encoded
            random part is about 1.3 characters per byte.

    Raises:
        ValueError: If ``num_bytes`` is below ``MIN_KEY_BYTES``, or ``prefix``
            contains anything other than ASCII letters, digits, ``-`` or ``_``.
    """
    if num_bytes < MIN_KEY_BYTES:
        raise ValueError(f"num_bytes must be at least {MIN_KEY_BYTES}")
    bare = prefix.replace("-", "").replace("_", "")
    if bare and not (bare.isascii() and bare.isalnum()):
        raise ValueError("prefix may only contain ASCII letters, digits, '-' or '_'")

    token = secrets.token_urlsafe(num_bytes)
    return f"{prefix}_{token}" if prefix else token

"""SHA-256 helpers."""

import hashlib

DIGEST_PREFIX = "sha256:"


def sha256_hex(data: bytes) -> str:
    """The lowercase hexadecimal SHA-256 of ``data``."""
    return hashlib.sha256(data).hexdigest()


def sha256_digest(data: bytes) -> str:
    """The SHA-256 of ``data`` in the ``sha256:<hex>`` form used in reports."""
    return DIGEST_PREFIX + sha256_hex(data)

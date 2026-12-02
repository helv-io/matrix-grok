"""GitHub-style HMAC signatures for the webhook and the callback.

Both directions use ``X-Hub-Signature-256: sha256=<hex>`` over the raw body.
The comparison is constant-time. A missing or wrong header is a mismatch.
"""

from __future__ import annotations

import hashlib
import hmac

SIGNATURE_HEADER = "X-Hub-Signature-256"


def sign_body(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def header_matches(secret: str, body: bytes, header: str | None) -> bool:
    expected = sign_body(secret, body)
    if header is None:
        return False
    presented = header.strip()
    prefix = "sha256="
    if len(presented) >= len(prefix) and presented[: len(prefix)].lower() == prefix:
        presented = prefix + presented[len(prefix) :].strip().lower()
    return hmac.compare_digest(expected.encode("utf-8"), presented.encode("utf-8"))

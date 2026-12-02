"""Match and strip the trigger token.

Only the configured account is allowed to trigger the bridge. The match is
case-insensitive and the token must sit on a boundary, so ``@grokbot`` does
not count as ``@grok``.
"""

from __future__ import annotations

import re


def _pattern(token: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(token)}(?!\w)", re.IGNORECASE)


def contains_trigger(body: str, token: str) -> bool:
    if not token or not body:
        return False
    return _pattern(token).search(body) is not None


def strip_trigger(body: str, token: str) -> str:
    """Remove every trigger token and tidy the whitespace that is left."""
    if not token:
        return (body or "").strip()
    cleaned = _pattern(token).sub(" ", body or "")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r" *\n *", "\n", cleaned)
    return cleaned.strip()


def triggering_body(sender: str, body: str, user_id: str, token: str) -> str | None:
    """Return the body with the token removed, or None if this message is not a trigger.

    ``None`` means "do not fire". An empty string means the message was only
    the token and the webhook should still be called.
    """
    if sender != user_id:
        return None
    if not contains_trigger(body, token):
        return None
    return strip_trigger(body, token)

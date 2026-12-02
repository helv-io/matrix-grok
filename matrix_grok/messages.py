"""JSON bodies for the outbound webhook and the threaded Matrix reply."""

from __future__ import annotations

import html
import json
from typing import Any

# The receiver checks these keys and no others. Keep this order.
OUTBOUND_KEYS = (
    "room_id",
    "event_id",
    "room_name",
    "sender",
    "body",
    "thread_root",
)


def thread_root_for(relates: dict[str, Any] | None, event_id: str) -> str:
    """Use the existing thread root, otherwise the triggering event itself."""
    if not isinstance(relates, dict):
        return event_id
    if relates.get("rel_type") != "m.thread":
        return event_id
    root = relates.get("event_id")
    if isinstance(root, str) and root:
        return root
    return event_id


def outbound_payload(
    *,
    room_id: str,
    event_id: str,
    room_name: str,
    sender: str,
    body: str,
    thread_root: str,
) -> dict[str, str]:
    return {
        "room_id": room_id,
        "event_id": event_id,
        "room_name": room_name,
        "sender": sender,
        "body": body,
        "thread_root": thread_root,
    }


def dump_payload(payload: dict[str, str]) -> bytes:
    """Canonical bytes that the signature is computed over.

    Callers must send these exact bytes. Re-serializing the parsed JSON on the
    other side would break the signature.
    """
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def thread_reply_content(text: str, thread_root: str, in_reply_to: str) -> dict[str, Any]:
    """m.room.message that threads under ``thread_root`` and falls back to a reply.

    ``is_falling_back`` plus ``m.in_reply_to`` is what clients that do not
    understand threads use to render the message as a reply to the trigger.
    """
    formatted = html.escape(text).replace("\n", "<br>\n")
    return {
        "msgtype": "m.text",
        "body": text,
        "format": "org.matrix.custom.html",
        "formatted_body": formatted,
        "m.relates_to": {
            "rel_type": "m.thread",
            "event_id": thread_root,
            "is_falling_back": True,
            "m.in_reply_to": {"event_id": in_reply_to},
        },
    }

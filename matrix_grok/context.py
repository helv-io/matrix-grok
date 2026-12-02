"""Room history for GET /context: decrypted messages, newest last."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from nio import AsyncClient, MegolmEvent, MessageDirection, RoomMessagesError

DEFAULT_LIMIT = 50
MAX_LIMIT = 200

# Only message events. Membership and other state events are noise for context.
_MESSAGE_FILTER: dict[str, Any] = {"types": ["m.room.message", "m.room.encrypted"]}


class ContextError(Exception):
    """A history fetch failed. ``status`` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


def context_signing_string(room_id: str, limit: str | None) -> str:
    """The text a GET /context request signs: the room id, a newline, the limit as sent.

    A missing ``limit`` signs as an empty string.
    """
    return f"{room_id}\n{limit if limit is not None else ''}"


def parse_limit(raw: str | None) -> int:
    """Query value to a row count. Missing means the default, above the cap means the cap."""
    if raw is None or not raw.strip():
        return DEFAULT_LIMIT
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError("limit must be an integer") from exc
    if value < 1:
        raise ValueError("limit must be at least 1")
    return min(value, MAX_LIMIT)


def _thread_root(event: object) -> str | None:
    source = getattr(event, "source", None)
    content = source.get("content") if isinstance(source, dict) else None
    relates = content.get("m.relates_to") if isinstance(content, dict) else None
    if isinstance(relates, dict) and relates.get("rel_type") == "m.thread":
        root = relates.get("event_id")
        if isinstance(root, str) and root:
            return root
    return None


def message_dict(event: object) -> dict[str, Any] | None:
    """One decrypted message as JSON, or None for anything without a text body."""
    body = getattr(event, "body", None)
    event_id = getattr(event, "event_id", None)
    sender = getattr(event, "sender", None)
    if not isinstance(body, str) or not isinstance(event_id, str) or not isinstance(sender, str):
        return None
    ts = getattr(event, "server_timestamp", 0)
    ts = ts if isinstance(ts, int) else 0
    return {
        "event_id": event_id,
        "sender": sender,
        "timestamp": ts,
        "time": datetime.fromtimestamp(ts / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "body": body,
        "thread_root": _thread_root(event),
    }


async def fetch_context(client: AsyncClient, room_id: str, limit: int) -> dict[str, Any]:
    """Last ``limit`` events of ``room_id``, oldest first.

    nio decrypts Megolm events in the response when the session key is known.
    The ones it cannot decrypt are counted, not returned.
    """
    try:
        response = await client.room_messages(
            room_id,
            direction=MessageDirection.back,
            limit=limit,
            message_filter=_MESSAGE_FILTER,
        )
    except Exception as exc:
        raise ContextError(f"history request failed: {exc}") from exc
    if isinstance(response, RoomMessagesError):
        code = getattr(response, "status_code", "") or ""
        if code == "M_FORBIDDEN":
            raise ContextError("account is not in that room", 403)
        if code == "M_NOT_FOUND":
            raise ContextError("room not found", 404)
        raise ContextError(f"history request failed: {response}")

    messages: list[dict[str, Any]] = []
    undecryptable = 0
    # Backward pagination returns newest first. Callers want a transcript.
    for event in reversed(response.chunk):
        if isinstance(event, MegolmEvent):
            undecryptable += 1
            continue
        item = message_dict(event)
        if item is not None:
            messages.append(item)
    return {"room_id": room_id, "messages": messages, "undecryptable": undecryptable}

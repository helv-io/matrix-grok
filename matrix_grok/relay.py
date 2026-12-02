"""Decide whether one room message should be forwarded."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from matrix_grok.dedupe import EventDedupe
from matrix_grok.messages import outbound_payload, thread_root_for
from matrix_grok.trigger import triggering_body


@dataclass(frozen=True)
class Incoming:
    room_id: str
    event_id: str
    room_name: str
    sender: str
    body: str
    origin_server_ts: int
    relates: dict[str, Any] | None = None


def history_cutoff(started_ms: int, sync_token: str | None) -> int | None:
    """Timestamp floor for the initial sync.

    With no stored sync token the first ``/sync`` includes recent history.
    Drop anything from before this process started. A stored token already
    continues from the last event, so later starts must not apply the floor:
    messages that arrived while the process was stopped are new to the bridge
    even though their timestamp is older than this start.
    """
    if sync_token:
        return None
    return started_ms


def evaluate(
    incoming: Incoming,
    *,
    user_id: str,
    token: str,
    allow: frozenset[str],
    ignore_before_ms: int | None,
    dedupe: EventDedupe,
) -> dict[str, str] | None:
    """Return the outbound webhook object, or None when the message is ignored."""
    if allow and incoming.room_id not in allow:
        return None
    if ignore_before_ms is not None and incoming.origin_server_ts <= ignore_before_ms:
        return None
    body = triggering_body(incoming.sender, incoming.body, user_id, token)
    if body is None:
        return None
    if not dedupe.claim(incoming.event_id):
        return None
    root = thread_root_for(incoming.relates, incoming.event_id)
    return outbound_payload(
        room_id=incoming.room_id,
        event_id=incoming.event_id,
        room_name=incoming.room_name,
        sender=incoming.sender,
        body=body,
        thread_root=root,
    )

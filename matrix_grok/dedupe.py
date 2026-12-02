"""Remember event ids so a replayed sync does not fire the webhook twice."""

from __future__ import annotations


class EventDedupe:
    def __init__(self) -> None:
        self._seen: set[str] = set()

    def claim(self, event_id: str) -> bool:
        """Return True the first time ``event_id`` is claimed."""
        if not event_id or event_id in self._seen:
            return False
        self._seen.add(event_id)
        return True

    def __contains__(self, event_id: str) -> bool:
        return event_id in self._seen

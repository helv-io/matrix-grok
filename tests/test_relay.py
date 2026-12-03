"""Who gets forwarded: sender, history floor, allow-list, dedupe."""

from __future__ import annotations

import unittest

from matrix_grok.dedupe import EventDedupe
from matrix_grok.relay import Incoming, evaluate, history_cutoff

USER = "@user:example.com"


def _incoming(**overrides: object) -> Incoming:
    data: dict[str, object] = {
        "room_id": "!r:example.com",
        "event_id": "$e1",
        "room_name": "Room",
        "sender": USER,
        "body": "@grok hello",
        "origin_server_ts": 5_000,
        "relates": None,
    }
    data.update(overrides)
    return Incoming(**data)  # type: ignore[arg-type]


def _eval(incoming: Incoming, **overrides: object) -> dict[str, str] | None:
    kwargs: dict[str, object] = {
        "user_id": USER,
        "token": "@grok",
        "allow": frozenset(),
        "ignore_before_ms": 1_000,
        "dedupe": EventDedupe(),
    }
    kwargs.update(overrides)
    return evaluate(incoming, **kwargs)  # type: ignore[arg-type]


class RelayTest(unittest.TestCase):
    def test_matching_message_builds_the_payload(self) -> None:
        payload = _eval(_incoming())
        assert payload is not None
        self.assertEqual(payload["body"], "hello")
        self.assertEqual(payload["sender"], USER)
        self.assertEqual(payload["thread_root"], "$e1")
        self.assertEqual(payload["room_name"], "Room")

    def test_payload_carries_room_id_and_the_triggering_event_id(self) -> None:
        payload = _eval(_incoming(room_id="!ctx:example.com", event_id="$trigger"))
        assert payload is not None
        self.assertEqual(payload["room_id"], "!ctx:example.com")
        self.assertEqual(payload["event_id"], "$trigger")
        self.assertEqual(payload["body"], "hello")

    def test_existing_thread_is_kept(self) -> None:
        incoming = _incoming(
            relates={"rel_type": "m.thread", "event_id": "$root"},
        )
        payload = _eval(incoming)
        assert payload is not None
        self.assertEqual(payload["thread_root"], "$root")

    def test_other_people_do_not_fire(self) -> None:
        self.assertIsNone(_eval(_incoming(sender="@else:example.com")))

    def test_history_floor_drops_old_events(self) -> None:
        self.assertIsNone(_eval(_incoming(origin_server_ts=1_000)))
        self.assertIsNone(_eval(_incoming(origin_server_ts=999)))
        self.assertIsNotNone(_eval(_incoming(origin_server_ts=1_001)))

    def test_allow_list(self) -> None:
        allow = frozenset({"!ok:example.com"})
        self.assertIsNone(_eval(_incoming(), allow=allow))
        payload = _eval(_incoming(room_id="!ok:example.com"), allow=allow)
        self.assertIsNotNone(payload)

    def test_dedupe(self) -> None:
        dedupe = EventDedupe()
        first = _eval(_incoming(), dedupe=dedupe)
        second = _eval(_incoming(), dedupe=dedupe)
        other = _eval(_incoming(event_id="$e2"), dedupe=dedupe)
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertIsNotNone(other)

    def test_ignored_event_is_not_claimed(self) -> None:
        dedupe = EventDedupe()
        self.assertIsNone(_eval(_incoming(sender="@else:example.com"), dedupe=dedupe))
        self.assertNotIn("$e1", dedupe)

    def test_history_cutoff_helper(self) -> None:
        self.assertEqual(history_cutoff(50, None), 50)
        self.assertEqual(history_cutoff(50, ""), 50)
        self.assertIsNone(history_cutoff(50, "s123"))


if __name__ == "__main__":
    unittest.main()

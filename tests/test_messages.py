"""Outbound payload shape and the threaded reply content."""

from __future__ import annotations

import unittest

from matrix_grok.messages import (
    OUTBOUND_KEYS,
    outbound_payload,
    thread_reply_content,
    thread_root_for,
)


class MessagesTest(unittest.TestCase):
    def test_outbound_keys_are_exact(self) -> None:
        payload = outbound_payload(
            room_id="!r:example.com",
            event_id="$e",
            room_name="Name",
            sender="@user:example.com",
            body="hello",
            thread_root="$root",
        )
        self.assertEqual(tuple(payload), OUTBOUND_KEYS)
        self.assertEqual(set(payload), set(OUTBOUND_KEYS))

    def test_thread_root_from_an_existing_thread(self) -> None:
        relates = {"rel_type": "m.thread", "event_id": "$root", "is_falling_back": True}
        self.assertEqual(thread_root_for(relates, "$child"), "$root")

    def test_thread_root_falls_back_to_the_event(self) -> None:
        self.assertEqual(thread_root_for(None, "$e"), "$e")
        self.assertEqual(
            thread_root_for({"rel_type": "m.reference", "event_id": "$other"}, "$e"),
            "$e",
        )
        self.assertEqual(thread_root_for({"rel_type": "m.thread"}, "$e"), "$e")

    def test_thread_relation(self) -> None:
        content = thread_reply_content("a < b\nc", "$root", "$src")
        self.assertEqual(content["msgtype"], "m.text")
        self.assertEqual(content["body"], "a < b\nc")
        self.assertEqual(content["format"], "org.matrix.custom.html")
        self.assertEqual(content["formatted_body"], "a &lt; b<br>\nc")
        relates = content["m.relates_to"]
        self.assertEqual(relates["rel_type"], "m.thread")
        self.assertEqual(relates["event_id"], "$root")
        self.assertIs(relates["is_falling_back"], True)
        self.assertEqual(relates["m.in_reply_to"], {"event_id": "$src"})


if __name__ == "__main__":
    unittest.main()

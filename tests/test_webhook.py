"""Outbound request bytes, content type, and the optional bearer."""

from __future__ import annotations

import json
import unittest

from matrix_grok.messages import outbound_payload
from matrix_grok.signing import SIGNATURE_HEADER, header_matches
from matrix_grok.webhook import WebhookClient, webhook_headers

SECRET = "test-secret"


def _payload() -> dict[str, str]:
    return outbound_payload(
        room_id="!r:example.com",
        event_id="$e",
        room_name="Room",
        sender="@user:example.com",
        body="hello",
        thread_root="$e",
    )


class WebhookHeadersTest(unittest.TestCase):
    def test_signature_and_content_type_without_bearer(self) -> None:
        client = WebhookClient(
            "https://grok-bot.example.com/webhook",
            SECRET,
            bearer=False,
            session=None,  # type: ignore[arg-type]
        )
        body, headers = client.build(_payload())
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(tuple(headers), ("Content-Type", SIGNATURE_HEADER, "User-Agent"))
        self.assertNotIn("Authorization", headers)
        self.assertTrue(header_matches(SECRET, body, headers[SIGNATURE_HEADER]))
        self.assertTrue(headers["User-Agent"].startswith("matrix-grok/"))

    def test_bearer_is_added_and_signature_stays(self) -> None:
        body = b"{}"
        headers = webhook_headers(SECRET, body, bearer=True)
        self.assertEqual(headers["Authorization"], f"Bearer {SECRET}")
        self.assertIn(SIGNATURE_HEADER, headers)
        self.assertTrue(header_matches(SECRET, body, headers[SIGNATURE_HEADER]))

    def test_body_keys_survive_the_bytes(self) -> None:
        client = WebhookClient("http://localhost/hook", SECRET, bearer=False, session=None)  # type: ignore[arg-type]
        body, _headers = client.build(_payload())
        self.assertIn(b'"thread_root":"$e"', body)

    def test_signed_body_has_room_id_and_event_id_for_context_lookups(self) -> None:
        client = WebhookClient("http://localhost/hook", SECRET, bearer=False, session=None)  # type: ignore[arg-type]
        body, _headers = client.build(_payload())
        sent = json.loads(body)
        self.assertEqual(sent["room_id"], "!r:example.com")
        self.assertEqual(sent["event_id"], "$e")
        self.assertNotIn(b" ", body)


if __name__ == "__main__":
    unittest.main()

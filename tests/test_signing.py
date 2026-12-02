"""X-Hub-Signature-256 over the raw body."""

from __future__ import annotations

import hashlib
import hmac
import unittest

from matrix_grok.messages import dump_payload, outbound_payload
from matrix_grok.signing import SIGNATURE_HEADER, header_matches, sign_body

SECRET = "test-secret"
BODY = (
    b'{"room_id":"!r:example.com","event_id":"$e","room_name":"Room",'
    b'"sender":"@user:example.com","body":"hello","thread_root":"$e"}'
)
DIGEST = "084ab60c8d7ea91d36a30383df70dacff88a41fd570122b6e9d0d23e85a2ea92"


class SigningTest(unittest.TestCase):
    def test_header_name_is_github_style(self) -> None:
        self.assertEqual(SIGNATURE_HEADER, "X-Hub-Signature-256")
        self.assertNotEqual(SIGNATURE_HEADER, "X-Signature")

    def test_known_vector(self) -> None:
        expected = hmac.new(SECRET.encode(), BODY, hashlib.sha256).hexdigest()
        self.assertEqual(expected, DIGEST)
        self.assertEqual(sign_body(SECRET, BODY), f"sha256={DIGEST}")

    def test_payload_bytes_match_the_vector(self) -> None:
        payload = outbound_payload(
            room_id="!r:example.com",
            event_id="$e",
            room_name="Room",
            sender="@user:example.com",
            body="hello",
            thread_root="$e",
        )
        self.assertEqual(dump_payload(payload), BODY)
        self.assertTrue(header_matches(SECRET, BODY, f"sha256={DIGEST}"))

    def test_accepts_uppercase_hex(self) -> None:
        self.assertTrue(header_matches(SECRET, BODY, f"sha256={DIGEST.upper()}"))

    def test_rejects_tampered_body(self) -> None:
        self.assertFalse(header_matches(SECRET, BODY + b" ", f"sha256={DIGEST}"))

    def test_rejects_wrong_secret(self) -> None:
        self.assertFalse(header_matches("other", BODY, f"sha256={DIGEST}"))

    def test_rejects_missing_and_wrong_prefix(self) -> None:
        self.assertFalse(header_matches(SECRET, BODY, None))
        self.assertFalse(header_matches(SECRET, BODY, ""))
        self.assertFalse(header_matches(SECRET, BODY, f"sha1={DIGEST}"))


if __name__ == "__main__":
    unittest.main()

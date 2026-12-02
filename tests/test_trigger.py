"""Trigger token: sender, case, and boundaries."""

from __future__ import annotations

import unittest

from matrix_grok.trigger import contains_trigger, strip_trigger, triggering_body

USER = "@user:example.com"
TOKEN = "@grok"


class TriggerTest(unittest.TestCase):
    def test_own_message_with_token(self) -> None:
        body = triggering_body(USER, "hey @grok what time is it", USER, TOKEN)
        self.assertEqual(body, "hey what time is it")

    def test_case_insensitive(self) -> None:
        self.assertEqual(triggering_body(USER, "@GROK status", USER, TOKEN), "status")
        self.assertTrue(contains_trigger("ping @GrOk", TOKEN))

    def test_other_sender_ignored(self) -> None:
        self.assertIsNone(triggering_body("@someone:example.com", "@grok hello", USER, TOKEN))

    def test_missing_token_ignored(self) -> None:
        self.assertIsNone(triggering_body(USER, "hello there", USER, TOKEN))

    def test_token_inside_a_longer_word_does_not_match(self) -> None:
        self.assertIsNone(triggering_body(USER, "see @grokbot please", USER, TOKEN))
        self.assertFalse(contains_trigger("user@grok.com", TOKEN))

    def test_token_only_message_is_empty_body(self) -> None:
        self.assertEqual(triggering_body(USER, "  @grok  ", USER, TOKEN), "")

    def test_strip_removes_every_copy(self) -> None:
        self.assertEqual(strip_trigger("@grok and also @Grok", TOKEN), "and also")

    def test_punctuation_boundary(self) -> None:
        self.assertEqual(triggering_body(USER, "(@grok) hi", USER, TOKEN), "( ) hi")


if __name__ == "__main__":
    unittest.main()

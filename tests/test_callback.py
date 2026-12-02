"""POST /callback signature checks and GET /health."""

from __future__ import annotations

import json
import unittest

from aiohttp.test_utils import TestClient, TestServer

from matrix_grok.callback import create_app
from matrix_grok.signing import SIGNATURE_HEADER, sign_body

SECRET = "callback-secret"


class CallbackTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.posted: list[tuple[str, str, str, str]] = []
        self._ready = True

        async def reply(room_id: str, event_id: str, thread_root: str, text: str) -> str:
            self.posted.append((room_id, event_id, thread_root, text))
            return "$reply"

        app = create_app(
            secret=SECRET,
            trigger_token="@grok",
            ready=lambda: self._ready,
            reply=reply,
        )
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self) -> None:
        await self.client.close()

    def _body(self, **overrides: str) -> bytes:
        payload = {
            "room_id": "!r:example.com",
            "event_id": "$src",
            "thread_root": "$root",
            "text": "the answer",
        }
        payload.update(overrides)
        return json.dumps(payload).encode()

    async def test_valid_signature_posts_a_thread_reply(self) -> None:
        body = self._body()
        response = await self.client.post(
            "/callback",
            data=body,
            headers={SIGNATURE_HEADER: sign_body(SECRET, body)},
        )
        self.assertEqual(response.status, 200)
        data = await response.json()
        self.assertEqual(data["event_id"], "$reply")
        self.assertEqual(self.posted, [("!r:example.com", "$src", "$root", "the answer")])

    async def test_trigger_token_is_stripped_from_the_answer(self) -> None:
        body = self._body(text="see @Grok later")
        response = await self.client.post(
            "/callback",
            data=body,
            headers={SIGNATURE_HEADER: sign_body(SECRET, body)},
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(self.posted[0][3], "see later")

    async def test_invalid_signature_is_401_and_does_not_post(self) -> None:
        body = self._body()
        response = await self.client.post(
            "/callback",
            data=body,
            headers={SIGNATURE_HEADER: "sha256=" + "ab" * 32},
        )
        self.assertEqual(response.status, 401)
        self.assertEqual(self.posted, [])

    async def test_legacy_header_name_is_rejected(self) -> None:
        body = self._body()
        response = await self.client.post(
            "/callback",
            data=body,
            headers={"X-Signature": sign_body(SECRET, body)},
        )
        self.assertEqual(response.status, 401)
        self.assertEqual(self.posted, [])

    async def test_tampered_body_is_401(self) -> None:
        body = self._body()
        response = await self.client.post(
            "/callback",
            data=body + b" ",
            headers={SIGNATURE_HEADER: sign_body(SECRET, body)},
        )
        self.assertEqual(response.status, 401)

    async def test_missing_field_is_400(self) -> None:
        body = b'{"room_id":"!r:example.com"}'
        response = await self.client.post(
            "/callback",
            data=body,
            headers={SIGNATURE_HEADER: sign_body(SECRET, body)},
        )
        self.assertEqual(response.status, 400)
        self.assertEqual(self.posted, [])

    async def test_not_ready_is_503_after_a_valid_signature(self) -> None:
        self._ready = False
        body = self._body()
        response = await self.client.post(
            "/callback",
            data=body,
            headers={SIGNATURE_HEADER: sign_body(SECRET, body)},
        )
        self.assertEqual(response.status, 503)
        self.assertEqual(self.posted, [])

    async def test_health_is_open(self) -> None:
        up = await self.client.get("/health")
        self.assertEqual(up.status, 200)
        self._ready = False
        down = await self.client.get("/health")
        self.assertEqual(down.status, 503)


if __name__ == "__main__":
    unittest.main()

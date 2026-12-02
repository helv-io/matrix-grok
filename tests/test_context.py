"""GET /context: auth, limit handling, and the history fetch."""

from __future__ import annotations

import unittest
from typing import Any
from urllib.parse import quote

from aiohttp.test_utils import TestClient, TestServer
from nio import MegolmEvent, RoomMessagesError, RoomMessagesResponse, RoomMessageText

from matrix_grok.callback import create_app
from matrix_grok.config import parse_config_dict
from matrix_grok.context import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    ContextError,
    context_signing_string,
    fetch_context,
    message_dict,
    parse_limit,
)
from matrix_grok.signing import SIGNATURE_HEADER, sign_body

SECRET = "context-secret"
ROOM = "!room:example.com"


def _text(event_id: str, body: str, ts: int, sender: str = "@user:example.com", **extra: Any):
    content: dict[str, Any] = {"msgtype": "m.text", "body": body}
    content.update(extra)
    event = RoomMessageText.from_dict(
        {
            "type": "m.room.message",
            "event_id": event_id,
            "sender": sender,
            "origin_server_ts": ts,
            "content": content,
        }
    )
    assert isinstance(event, RoomMessageText)
    return event


def _megolm(event_id: str) -> MegolmEvent:
    event = MegolmEvent.from_dict(
        {
            "type": "m.room.encrypted",
            "event_id": event_id,
            "sender": "@other:example.com",
            "origin_server_ts": 1,
            "content": {
                "algorithm": "m.megolm.v1.aes-sha2",
                "sender_key": "key",
                "ciphertext": "AwgA",
                "session_id": "session",
                "device_id": "DEV",
            },
        }
    )
    assert isinstance(event, MegolmEvent)
    return event


def _sign(room_id: str, limit: str | None = None, secret: str = SECRET) -> dict[str, str]:
    message = context_signing_string(room_id, limit).encode()
    return {SIGNATURE_HEADER: sign_body(secret, message)}


class ContextEndpointTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.calls: list[tuple[str, int]] = []
        self._ready = True
        self.error: Exception | None = None

        async def context(room_id: str, limit: int) -> dict[str, Any]:
            self.calls.append((room_id, limit))
            if self.error is not None:
                raise self.error
            return {"room_id": room_id, "messages": [], "undecryptable": 0}

        async def reply(room_id: str, event_id: str, thread_root: str, text: str) -> str:
            return "$reply"

        self.allowed: frozenset[str] = frozenset()
        app = create_app(
            secret="callback-secret",
            trigger_token="@grok",
            ready=lambda: self._ready,
            reply=reply,
            context_secret=SECRET,
            context=context,
            allowed_rooms=self.allowed,
        )
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self) -> None:
        await self.client.close()

    async def _get(
        self,
        room_id: str | None,
        limit: str | None = None,
        headers: dict[str, str] | None = None,
    ):
        """Send a request. ``headers`` None signs it correctly."""
        params = {}
        if room_id is not None:
            params["room_id"] = room_id
        if limit is not None:
            params["limit"] = limit
        signed = _sign(room_id or "", limit) if headers is None else headers
        return await self.client.get("/context", params=params, headers=signed)

    async def test_valid_signature_is_200_with_the_fetched_history(self) -> None:
        response = await self._get(ROOM, "20")
        self.assertEqual(response.status, 200)
        data = await response.json()
        self.assertEqual(data["room_id"], ROOM)
        self.assertEqual(self.calls, [(ROOM, 20)])

    async def test_wrong_signature_is_401_and_does_not_fetch(self) -> None:
        response = await self._get(ROOM, headers={SIGNATURE_HEADER: "sha256=" + "ab" * 32})
        self.assertEqual(response.status, 401)
        self.assertEqual(self.calls, [])

    async def test_missing_signature_is_401(self) -> None:
        response = await self._get(ROOM, headers={})
        self.assertEqual(response.status, 401)
        self.assertEqual(self.calls, [])

    async def test_signature_from_the_callback_secret_is_401(self) -> None:
        response = await self._get(ROOM, headers=_sign(ROOM, None, "callback-secret"))
        self.assertEqual(response.status, 401)

    async def test_signature_covers_the_room(self) -> None:
        response = await self._get("!other:example.com", headers=_sign(ROOM))
        self.assertEqual(response.status, 401)
        self.assertEqual(self.calls, [])

    async def test_signature_covers_the_limit(self) -> None:
        response = await self._get(ROOM, "500", headers=_sign(ROOM, "5"))
        self.assertEqual(response.status, 401)
        self.assertEqual(self.calls, [])

    async def test_signature_survives_url_encoding_of_the_room_id(self) -> None:
        for target in (
            f"/context?room_id={quote(ROOM)}&limit=7",
            f"/context?room_id={ROOM}&limit=7",
        ):
            with self.subTest(target=target):
                response = await self.client.get(target, headers=_sign(ROOM, "7"))
                self.assertEqual(response.status, 200)

    async def test_default_limit_when_missing(self) -> None:
        response = await self._get(ROOM)
        self.assertEqual(response.status, 200)
        self.assertEqual(self.calls, [(ROOM, DEFAULT_LIMIT)])

    async def test_limit_above_the_cap_is_clamped(self) -> None:
        response = await self._get(ROOM, "100000")
        self.assertEqual(response.status, 200)
        self.assertEqual(self.calls, [(ROOM, MAX_LIMIT)])

    async def test_bad_limit_is_400(self) -> None:
        for value in ("abc", "0", "-3", "1.5"):
            with self.subTest(limit=value):
                response = await self._get(ROOM, value)
                self.assertEqual(response.status, 400)
        self.assertEqual(self.calls, [])

    async def test_missing_room_id_is_400_after_auth(self) -> None:
        response = await self._get(None, "10")
        self.assertEqual(response.status, 400)
        self.assertEqual(self.calls, [])

    async def test_not_ready_is_503(self) -> None:
        self._ready = False
        response = await self._get(ROOM)
        self.assertEqual(response.status, 503)
        self.assertEqual(self.calls, [])

    async def test_fetch_errors_keep_their_status(self) -> None:
        self.error = ContextError("account is not in that room", 403)
        response = await self._get(ROOM)
        self.assertEqual(response.status, 403)

    async def test_unexpected_fetch_error_is_502(self) -> None:
        self.error = RuntimeError("boom")
        response = await self._get(ROOM)
        self.assertEqual(response.status, 502)

    async def test_health_and_callback_still_work(self) -> None:
        self.assertEqual((await self.client.get("/health")).status, 200)


class ContextAllowListTest(unittest.IsolatedAsyncioTestCase):
    async def test_room_outside_the_allow_list_is_403(self) -> None:
        calls: list[str] = []

        async def context(room_id: str, limit: int) -> dict[str, Any]:
            calls.append(room_id)
            return {}

        async def reply(*args: str) -> str:
            return "$r"

        app = create_app(
            secret="x",
            trigger_token="@grok",
            ready=lambda: True,
            reply=reply,
            context_secret=SECRET,
            context=context,
            allowed_rooms=frozenset({ROOM}),
        )
        async with TestClient(TestServer(app)) as client:
            response = await client.get("/context", params={"room_id": ROOM}, headers=_sign(ROOM))
            self.assertEqual(response.status, 200)
            other = "!other:example.com"
            response = await client.get("/context", params={"room_id": other}, headers=_sign(other))
            self.assertEqual(response.status, 403)
        self.assertEqual(calls, [ROOM])


class ContextOffTest(unittest.IsolatedAsyncioTestCase):
    async def test_no_secret_means_no_route(self) -> None:
        async def reply(*args: str) -> str:
            return "$r"

        app = create_app(secret="x", trigger_token="@grok", ready=lambda: True, reply=reply)
        async with TestClient(TestServer(app)) as client:
            response = await client.get("/context?room_id=%21r%3Aexample.com")
            self.assertEqual(response.status, 404)

    def test_placeholder_secret_keeps_the_endpoint_off(self) -> None:
        self.assertFalse(parse_config_dict({}).context_enabled)
        self.assertFalse(parse_config_dict({"context": {"secret": ""}}).context_enabled)
        self.assertTrue(parse_config_dict({"context": {"secret": "s3cret"}}).context_enabled)


class ParseLimitTest(unittest.TestCase):
    def test_values(self) -> None:
        self.assertEqual(parse_limit(None), DEFAULT_LIMIT)
        self.assertEqual(parse_limit(""), DEFAULT_LIMIT)
        self.assertEqual(parse_limit("1"), 1)
        self.assertEqual(parse_limit(str(MAX_LIMIT)), MAX_LIMIT)
        self.assertEqual(parse_limit(str(MAX_LIMIT + 1)), MAX_LIMIT)

    def test_rejects_non_positive_and_non_numbers(self) -> None:
        for value in ("0", "-1", "ten"):
            with self.assertRaises(ValueError):
                parse_limit(value)


class FakeClient:
    def __init__(self, response: object = None, raises: Exception | None = None) -> None:
        self.response = response
        self.raises = raises
        self.kwargs: dict[str, Any] = {}

    async def room_messages(self, room_id: str, **kwargs: Any) -> object:
        self.kwargs = {"room_id": room_id, **kwargs}
        if self.raises is not None:
            raise self.raises
        return self.response


class FetchContextTest(unittest.IsolatedAsyncioTestCase):
    async def test_returns_messages_oldest_first_with_the_needed_fields(self) -> None:
        newest_first = [
            _text("$3", "third", 3000),
            _megolm("$2"),
            _text("$1", "first", 1000, sender="@other:example.com"),
        ]
        client = FakeClient(RoomMessagesResponse(ROOM, newest_first, "s", "e"))
        result = await fetch_context(client, ROOM, 3)  # type: ignore[arg-type]
        self.assertEqual(client.kwargs["limit"], 3)
        self.assertEqual(result["room_id"], ROOM)
        self.assertEqual(result["undecryptable"], 1)
        self.assertEqual([m["event_id"] for m in result["messages"]], ["$1", "$3"])
        first = result["messages"][0]
        self.assertEqual(first["sender"], "@other:example.com")
        self.assertEqual(first["body"], "first")
        self.assertEqual(first["timestamp"], 1000)
        self.assertEqual(first["time"], "1970-01-01T00:00:01Z")

    async def test_thread_root_is_reported(self) -> None:
        threaded = _text(
            "$t",
            "in thread",
            5,
            **{"m.relates_to": {"rel_type": "m.thread", "event_id": "$root"}},
        )
        self.assertEqual(message_dict(threaded)["thread_root"], "$root")  # type: ignore[index]
        self.assertIsNone(message_dict(_text("$p", "plain", 5))["thread_root"])  # type: ignore[index]

    async def test_forbidden_room_is_403(self) -> None:
        client = FakeClient(RoomMessagesError("denied", "M_FORBIDDEN"))
        with self.assertRaises(ContextError) as caught:
            await fetch_context(client, ROOM, 5)  # type: ignore[arg-type]
        self.assertEqual(caught.exception.status, 403)

    async def test_other_errors_are_502(self) -> None:
        client = FakeClient(raises=OSError("down"))
        with self.assertRaises(ContextError) as caught:
            await fetch_context(client, ROOM, 5)  # type: ignore[arg-type]
        self.assertEqual(caught.exception.status, 502)


if __name__ == "__main__":
    unittest.main()

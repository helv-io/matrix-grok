"""Inbound HTTP: POST /callback and GET /health."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiohttp import web

from matrix_grok.context import ContextError, context_signing_string, parse_limit
from matrix_grok.signing import SIGNATURE_HEADER, header_matches
from matrix_grok.trigger import strip_trigger

log = logging.getLogger("matrix_grok.callback")

ReplyFunc = Callable[[str, str, str, str], Awaitable[str]]
ReadyFunc = Callable[[], bool]
ContextFunc = Callable[[str, int], Awaitable[dict[str, Any]]]

_SECRET: web.AppKey[str] = web.AppKey("secret", str)
_TRIGGER: web.AppKey[str] = web.AppKey("trigger_token", str)
_READY: web.AppKey[ReadyFunc] = web.AppKey("ready")
_REPLY: web.AppKey[ReplyFunc] = web.AppKey("reply")
_CONTEXT_SECRET: web.AppKey[str] = web.AppKey("context_secret", str)
_CONTEXT: web.AppKey[ContextFunc] = web.AppKey("context")
_ROOMS: web.AppKey[frozenset[str]] = web.AppKey("rooms")

_REQUIRED = ("room_id", "event_id", "thread_root", "text")


def create_app(
    *,
    secret: str,
    trigger_token: str,
    ready: ReadyFunc,
    reply: ReplyFunc,
    context_secret: str = "",
    context: ContextFunc | None = None,
    allowed_rooms: frozenset[str] = frozenset(),
) -> web.Application:
    app = web.Application(client_max_size=1024 * 1024)
    app[_SECRET] = secret
    app[_TRIGGER] = trigger_token
    app[_READY] = ready
    app[_REPLY] = reply
    app.router.add_get("/health", health)
    app.router.add_post("/callback", callback)
    if context is not None and context_secret:
        app[_CONTEXT_SECRET] = context_secret
        app[_CONTEXT] = context
        app[_ROOMS] = allowed_rooms
        app.router.add_get("/context", room_context)
    return app


async def health(request: web.Request) -> web.Response:
    if request.app[_READY]():
        return web.json_response({"status": "ok"})
    return web.json_response({"status": "starting"}, status=503)


async def callback(request: web.Request) -> web.Response:
    body = await request.read()
    presented = request.headers.get(SIGNATURE_HEADER)
    if not header_matches(request.app[_SECRET], body, presented):
        return web.json_response({"error": "unauthorized"}, status=401)

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return web.json_response({"error": "invalid json"}, status=400)
    if not isinstance(payload, dict):
        return web.json_response({"error": "invalid json"}, status=400)

    try:
        fields = _fields(payload)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)

    text = strip_trigger(fields["text"], request.app[_TRIGGER])
    if not text:
        return web.json_response({"error": "empty text"}, status=400)

    if not request.app[_READY]():
        return web.json_response({"error": "not ready"}, status=503)

    try:
        event_id = await request.app[_REPLY](
            fields["room_id"],
            fields["event_id"],
            fields["thread_root"],
            text,
        )
    except Exception:
        log.warning(
            "failed to post reply in %s for %s",
            fields["room_id"],
            fields["event_id"],
            exc_info=True,
        )
        return web.json_response({"error": "send failed"}, status=502)

    log.info("posted reply %s in %s", event_id, fields["room_id"])
    return web.json_response({"ok": True, "event_id": event_id})


async def room_context(request: web.Request) -> web.Response:
    """GET /context?room_id=...&limit=50.

    ``X-Hub-Signature-256`` is HMAC-SHA256, keyed with ``context.secret``, of
    ``context_signing_string(room_id, limit)``. That is built from the decoded
    values, not the raw URL, because HTTP clients and proxies re-encode
    ``!`` and ``:`` in room ids and a signature over the URL would break.
    """
    room_id = request.query.get("room_id", "")
    limit_raw = request.query.get("limit")
    message = context_signing_string(room_id, limit_raw).encode("utf-8")
    presented = request.headers.get(SIGNATURE_HEADER)
    if not header_matches(request.app[_CONTEXT_SECRET], message, presented):
        return web.json_response({"error": "unauthorized"}, status=401)

    room_id = room_id.strip()
    if not room_id:
        return web.json_response({"error": "missing room_id"}, status=400)
    try:
        limit = parse_limit(limit_raw)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)

    allowed = request.app[_ROOMS]
    if allowed and room_id not in allowed:
        return web.json_response({"error": "room not allowed"}, status=403)
    if not request.app[_READY]():
        return web.json_response({"error": "not ready"}, status=503)

    try:
        result = await request.app[_CONTEXT](room_id, limit)
    except ContextError as exc:
        log.warning("context fetch failed for %s: %s", room_id, exc)
        return web.json_response({"error": str(exc)}, status=exc.status)
    except Exception:
        log.warning("context fetch failed for %s", room_id, exc_info=True)
        return web.json_response({"error": "fetch failed"}, status=502)
    return web.json_response(result)


def _fields(payload: dict[str, Any]) -> dict[str, str]:
    found: dict[str, str] = {}
    for key in _REQUIRED:
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"missing {key}")
        found[key] = value
    return found

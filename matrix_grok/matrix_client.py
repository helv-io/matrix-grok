"""Sync loop, trigger handling, and threaded sends on one AsyncClient."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout
from nio import (
    AsyncClient,
    LocalProtocolError,
    MegolmEvent,
    RoomMessageText,
    RoomSendError,
    WhoamiError,
)

from matrix_grok.config import AppConfig
from matrix_grok.context import fetch_context
from matrix_grok.dedupe import EventDedupe
from matrix_grok.e2ee import (
    IGNORE_UNVERIFIED_DEVICES,
    build_client_config,
    load_pickle_key,
    trust_own_devices,
)
from matrix_grok.errors import AuthRejected, OperatorError
from matrix_grok.messages import thread_reply_content
from matrix_grok.relay import Incoming, evaluate, history_cutoff
from matrix_grok.webhook import WebhookClient

log = logging.getLogger("matrix_grok.matrix")

# First sync only. State (including m.room.encryption) is still returned.
# The timeline cap keeps a fresh store from pulling a long backlog that the
# timestamp floor would drop anyway.
_FIRST_SYNC_FILTER: dict[str, Any] = {"room": {"timeline": {"limit": 5}}}


def make_client(config: AppConfig) -> AsyncClient:
    if config.encryption.enabled:
        config.store_path.mkdir(parents=True, exist_ok=True)
        pickle_key = load_pickle_key(config.pickle_key_path)
        store_path: str | None = str(config.store_path)
        nio_config = build_client_config(True, pickle_key)
    else:
        store_path = ""
        nio_config = build_client_config(False, "")
    device_id = config.account.device_id or None
    return AsyncClient(
        config.homeserver.address,
        config.account.user_id,
        device_id=device_id,
        store_path=store_path,
        config=nio_config,
    )


def room_label(room: object) -> str:
    try:
        name = getattr(room, "display_name", "")
    except Exception:
        name = ""
    if isinstance(name, str) and name.strip():
        return name.strip()
    room_id = getattr(room, "room_id", "")
    return room_id if isinstance(room_id, str) else ""


class MatrixBridge:
    def __init__(
        self,
        config: AppConfig,
        client: AsyncClient,
        webhook: WebhookClient,
        *,
        started_ms: int,
    ) -> None:
        self.config = config
        self.client = client
        self.webhook = webhook
        self.started_ms = started_ms
        self.dedupe = EventDedupe()
        self.ready = asyncio.Event()
        self._ignore_before_ms: int | None = started_ms
        self._callbacks = False
        self._warned: set[str] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    def _ensure_callbacks(self) -> None:
        if self._callbacks:
            return
        self.client.add_event_callback(self.on_text, RoomMessageText)
        self.client.add_event_callback(self.on_megolm, MegolmEvent)
        self._callbacks = True

    async def run(self) -> None:
        """Sync until cancelled. Config and auth errors return instead of raising."""
        self._ensure_callbacks()
        watcher = asyncio.create_task(self._watch_synced())
        backoff = 2
        try:
            while True:
                try:
                    await self._sync_once()
                    return
                except asyncio.CancelledError:
                    raise
                except (OperatorError, AuthRejected):
                    raise
                except Exception:
                    log.exception("sync failed; retrying in %s seconds", backoff)
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, 60)
        finally:
            watcher.cancel()
            for task in self._tasks:
                task.cancel()
            await asyncio.gather(watcher, *self._tasks, return_exceptions=True)

    async def _sync_once(self) -> None:
        device_id = await self._resolve_device()
        self._open_session(device_id)
        since = self.client.loaded_sync_token or None
        self._ignore_before_ms = history_cutoff(self.started_ms, since)
        log.info(
            "syncing as %s device %s encryption=%s history_cutoff=%s",
            self.config.account.user_id,
            device_id or "-",
            self.config.encryption.enabled,
            self._ignore_before_ms if self._ignore_before_ms is not None else "token",
        )
        await self.client.sync_forever(
            timeout=30000,
            full_state=True,
            since=since,
            # A limited timeline is only for the very first sync. Continuing
            # from a stored token must not drop events that arrived while
            # the process was stopped.
            first_sync_filter=_FIRST_SYNC_FILTER if since is None else None,
        )

    async def _resolve_device(self) -> str | None:
        self.client.access_token = self.config.account.access_token
        self.client.user_id = self.config.account.user_id
        try:
            response = await self.client.whoami()
        except (ClientError, TimeoutError, OSError) as exc:
            raise ConnectionError(f"whoami failed: {exc}") from exc
        if isinstance(response, WhoamiError):
            code = response.status_code or ""
            if code in {"M_UNKNOWN_TOKEN", "M_MISSING_TOKEN", "M_FORBIDDEN", "M_USER_DEACTIVATED"}:
                raise AuthRejected(str(response))
            raise ConnectionError(f"whoami failed: {response}")
        if response.user_id != self.config.account.user_id:
            raise OperatorError(
                f"access token belongs to {response.user_id}, "
                f"config says {self.config.account.user_id}"
            )
        configured = self.config.account.device_id
        reported = response.device_id or ""
        if configured and reported and configured != reported:
            raise OperatorError(
                f"account.device_id is {configured} but this token belongs to {reported}"
            )
        device_id = configured or reported or None
        if self.config.encryption.enabled and not device_id:
            raise OperatorError(
                "encryption is enabled but the access token has no device id. "
                "Set account.device_id to the device that owns the token."
            )
        return device_id

    def _open_session(self, device_id: str | None) -> None:
        token = self.config.account.access_token
        user_id = self.config.account.user_id
        if self.config.encryption.enabled:
            assert device_id
            # restore_login loads the sqlite store and the Olm account.
            # A second call after a retry is a no-op once the store is loaded.
            if self.client.store is None:
                self.client.restore_login(user_id, device_id, token)
            else:
                self.client.user_id = user_id
                self.client.device_id = device_id
                self.client.access_token = token
            return
        self.client.user_id = user_id
        self.client.access_token = token
        if device_id:
            self.client.device_id = device_id

    async def _watch_synced(self) -> None:
        while True:
            await self.client.synced.wait()
            try:
                trusted = trust_own_devices(self.client)
            except Exception:
                log.exception("could not mark own devices trusted")
                trusted = []
            if trusted:
                log.info("trusted own devices: %s", ", ".join(trusted))
            if not self.ready.is_set():
                self.ready.set()
                log.info("synced and ready")

    async def on_text(self, room: object, event: RoomMessageText) -> None:
        try:
            content = {}
            source = event.source if isinstance(event.source, dict) else {}
            raw_content = source.get("content")
            if isinstance(raw_content, dict):
                content = raw_content
            relates = content.get("m.relates_to")
            payload = evaluate(
                Incoming(
                    room_id=getattr(room, "room_id", ""),
                    event_id=event.event_id,
                    room_name=room_label(room),
                    sender=event.sender,
                    body=event.body or "",
                    origin_server_ts=event.server_timestamp,
                    relates=relates if isinstance(relates, dict) else None,
                ),
                user_id=self.config.account.user_id,
                token=self.config.trigger.token,
                allow=frozenset(self.config.rooms.allow),
                ignore_before_ms=self._ignore_before_ms,
                dedupe=self.dedupe,
            )
        except Exception:
            log.exception("failed to read event %s", getattr(event, "event_id", ""))
            return
        if payload is None:
            return
        self._spawn(self.webhook.post(payload))

    async def on_megolm(self, room: object, event: MegolmEvent) -> None:
        event_id = getattr(event, "event_id", "")
        if not event_id or event_id in self._warned:
            return
        self._warned.add(event_id)
        room_id = getattr(room, "room_id", "") or getattr(event, "room_id", "")
        log.warning("could not decrypt event %s in %s; skipping", event_id, room_id)
        if self.client.olm is None:
            return
        try:
            await self.client.request_room_key(event)
        except LocalProtocolError as exc:
            log.debug("room key for %s was already requested: %s", event_id, exc)
        except Exception:
            # The skip warning above is the one line for this event.
            log.debug("room key request failed for %s", event_id, exc_info=True)

    async def reply(self, room_id: str, event_id: str, thread_root: str, text: str) -> str:
        return await send_thread_reply(
            self.client,
            room_id,
            text,
            thread_root,
            event_id,
        )

    async def context(self, room_id: str, limit: int) -> dict[str, Any]:
        return await fetch_context(self.client, room_id, limit)

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


async def send_thread_reply(
    client: AsyncClient,
    room_id: str,
    text: str,
    thread_root: str,
    in_reply_to: str,
) -> str:
    content = thread_reply_content(text, thread_root, in_reply_to)
    try:
        response = await client.room_send(
            room_id,
            "m.room.message",
            content,
            ignore_unverified_devices=IGNORE_UNVERIFIED_DEVICES,
        )
    except Exception as exc:
        raise RuntimeError(f"room send failed: {exc}") from exc
    if isinstance(response, RoomSendError):
        raise RuntimeError(f"room send failed: {response}")
    return response.event_id


def http_session() -> ClientSession:
    return ClientSession(timeout=ClientTimeout(total=30))

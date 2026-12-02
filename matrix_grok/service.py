"""Wire the sync loop and the callback server into one process."""

from __future__ import annotations

import logging
import time

from aiohttp import web

from matrix_grok.callback import create_app
from matrix_grok.config import AppConfig
from matrix_grok.errors import AuthRejected, OperatorError
from matrix_grok.matrix_client import MatrixBridge, http_session, make_client
from matrix_grok.webhook import WebhookClient

log = logging.getLogger("matrix_grok")


def now_ms() -> int:
    return time.time_ns() // 1_000_000


async def run(config: AppConfig) -> None:
    client = make_client(config)
    session = http_session()
    runner: web.AppRunner | None = None
    try:
        webhook = WebhookClient(
            config.webhook.url,
            config.webhook.secret,
            bearer=config.webhook.authorization_bearer,
            session=session,
        )
        bridge = MatrixBridge(config, client, webhook, started_ms=now_ms())
        context_secret = config.context.secret if config.context_enabled else ""
        if not context_secret:
            log.info("GET /context is off (context.secret is not set)")
        app = create_app(
            secret=config.callback.secret,
            trigger_token=config.trigger.token,
            ready=bridge.ready.is_set,
            reply=bridge.reply,
            context_secret=context_secret,
            context=bridge.context,
            allowed_rooms=frozenset(config.rooms.allow),
        )
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, config.callback_host, config.callback_port)
        await site.start()
        log.info("callback listening on %s:%s", config.callback_host, config.callback_port)
        await bridge.run()
    except AuthRejected as exc:
        log.error("access token was rejected: %s", exc)
    except OperatorError as exc:
        log.error("%s", exc)
    finally:
        if runner is not None:
            await runner.cleanup()
        await session.close()
        await client.close()

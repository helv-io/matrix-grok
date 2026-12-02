"""POST the outbound payload. Failures are logged and do not stop sync."""

from __future__ import annotations

import logging

from aiohttp import ClientSession

from matrix_grok import __version__
from matrix_grok.messages import dump_payload
from matrix_grok.signing import SIGNATURE_HEADER, sign_body

log = logging.getLogger("matrix_grok.webhook")


def webhook_headers(secret: str, body: bytes, *, bearer: bool) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        SIGNATURE_HEADER: sign_body(secret, body),
        "User-Agent": f"matrix-grok/{__version__}",
    }
    if bearer:
        headers["Authorization"] = f"Bearer {secret}"
    return headers


class WebhookClient:
    def __init__(
        self,
        url: str,
        secret: str,
        *,
        bearer: bool,
        session: ClientSession,
    ) -> None:
        self.url = url
        self.secret = secret
        self.bearer = bearer
        self.session = session

    def build(self, payload: dict[str, str]) -> tuple[bytes, dict[str, str]]:
        body = dump_payload(payload)
        return body, webhook_headers(self.secret, body, bearer=self.bearer)

    async def post(self, payload: dict[str, str]) -> None:
        body, headers = self.build(payload)
        try:
            async with self.session.post(self.url, data=body, headers=headers) as response:
                if response.status >= 400:
                    log.warning(
                        "webhook returned HTTP %s for event %s",
                        response.status,
                        payload.get("event_id", ""),
                    )
                else:
                    log.info(
                        "forwarded event %s in %s",
                        payload.get("event_id", ""),
                        payload.get("room_id", ""),
                    )
        except Exception:
            log.warning(
                "webhook post failed for event %s",
                payload.get("event_id", ""),
                exc_info=True,
            )

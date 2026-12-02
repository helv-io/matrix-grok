"""Olm setup for a user access token on matrix-nio 0.26.

nio 0.26 implements Olm and Megolm with vodozemac (the maintained successor
to libolm) and stores the account in a Sqlite database under ``store_path``.
``restore_login`` loads that store. ``sync_forever`` uploads device keys and
queries other devices on its own.

A brand-new store means a new Olm identity for the token's device. Other
clients learn the device from ``/keys/query`` and include it in later Megolm
sessions. Messages that arrive before a session key is available show up as
``MegolmEvent``. Those are logged once and skipped. ``request_room_key`` asks
the account's other devices for the session so a later message in that
session can decrypt.

Sends pass ``ignore_unverified_devices=True``. nio otherwise refuses to share
a group session when any device in the room is unverified, which is the
normal state for a fresh device that has not done interactive verification.
The flag still encrypts to those devices and marks them ignored for the
session. The account's own other devices are marked verified locally so the
user's daily client is not treated as untrusted.
"""

from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from nio import AsyncClientConfig

log = logging.getLogger("matrix_grok.e2ee")

# Passed to every room_send. See the module docstring.
IGNORE_UNVERIFIED_DEVICES = True


def build_client_config(encryption_enabled: bool, pickle_key: str) -> AsyncClientConfig:
    if encryption_enabled:
        return AsyncClientConfig(
            encryption_enabled=True,
            store_sync_tokens=True,
            pickle_key=pickle_key,
        )
    return AsyncClientConfig(
        encryption_enabled=False,
        store_sync_tokens=False,
    )


def load_pickle_key(path: Path) -> str:
    """Passphrase that encrypts the Olm account inside the sqlite store.

    Created once. Losing it makes the store unreadable, which is the same as
    deleting the store: the next start presents a new Olm identity.
    """
    if path.is_file():
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32)
    path.write_text(key + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    log.info("wrote a new crypto pickle key to %s", path)
    return key


def trust_own_devices(client: object) -> list[str]:
    """Mark this account's other devices verified. Returns ids newly trusted.

    ``client`` is an ``nio.AsyncClient`` once the store is loaded. Tests pass
    a stand-in with the same attributes.
    """
    if not getattr(client, "olm", None):
        return []
    user_id = getattr(client, "user_id", "")
    own_id = getattr(client, "device_id", "")
    store = getattr(client, "device_store", None)
    if not user_id or store is None or user_id not in store.users:
        return []
    trusted: list[str] = []
    for device in store.active_user_devices(user_id):
        if device.device_id == own_id or device.verified or device.blacklisted:
            continue
        verify = getattr(client, "verify_device", None)
        if verify is not None and verify(device):
            trusted.append(device.device_id)
    return trusted

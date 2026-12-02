"""Device trust, unverified-device policy, and undecryptable events.

No homeserver. The Olm stack is imported so a missing e2e extra fails here.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from matrix_grok.config import parse_config_dict
from matrix_grok.e2ee import IGNORE_UNVERIFIED_DEVICES, build_client_config, trust_own_devices
from matrix_grok.matrix_client import MatrixBridge, send_thread_reply
from matrix_grok.webhook import WebhookClient


class _Device:
    def __init__(
        self,
        user_id: str,
        device_id: str,
        *,
        verified: bool = False,
        blacklisted: bool = False,
    ) -> None:
        self.user_id = user_id
        self.device_id = device_id
        self.verified = verified
        self.blacklisted = blacklisted


class _Store:
    def __init__(self, devices: list[_Device]) -> None:
        self._devices = devices

    @property
    def users(self) -> set[str]:
        return {device.user_id for device in self._devices}

    def active_user_devices(self, user_id: str) -> list[_Device]:
        return [device for device in self._devices if device.user_id == user_id]


class _TrustClient:
    def __init__(self, devices: list[_Device]) -> None:
        self.olm = object()
        self.user_id = "@user:example.com"
        self.device_id = "BRIDGE"
        self.device_store = _Store(devices)
        self.verified: list[str] = []

    def verify_device(self, device: _Device) -> bool:
        if device.verified:
            return False
        device.verified = True
        self.verified.append(device.device_id)
        return True


class TrustTest(unittest.TestCase):
    def test_vodozemac_is_the_olm_implementation(self) -> None:
        import vodozemac

        self.assertTrue(hasattr(vodozemac, "Account"))

    def test_client_config_tracks_the_encryption_flag(self) -> None:
        enabled = build_client_config(True, "pickle-secret")
        self.assertTrue(enabled.encryption_enabled)
        self.assertTrue(enabled.store_sync_tokens)
        self.assertEqual(enabled.pickle_key, "pickle-secret")
        disabled = build_client_config(False, "unused")
        self.assertFalse(disabled.encryption_enabled)
        self.assertFalse(disabled.store_sync_tokens)

    def test_own_other_devices_are_trusted(self) -> None:
        own = _Device("@user:example.com", "PHONE")
        already = _Device("@user:example.com", "ELEMENT", verified=True)
        blocked = _Device("@user:example.com", "OLD", blacklisted=True)
        self_device = _Device("@user:example.com", "BRIDGE")
        other = _Device("@friend:example.com", "LAPTOP")
        client = _TrustClient([own, already, blocked, self_device, other])
        trusted = trust_own_devices(client)
        self.assertEqual(trusted, ["PHONE"])
        self.assertEqual(client.verified, ["PHONE"])
        self.assertFalse(other.verified)
        self.assertFalse(blocked.verified)

    def test_no_olm_means_nothing_to_trust(self) -> None:
        client = SimpleNamespace(olm=None, user_id="@user:example.com", device_id="BRIDGE")
        self.assertEqual(trust_own_devices(client), [])


class SendPolicyTest(unittest.IsolatedAsyncioTestCase):
    async def test_send_ignores_unverified_devices_and_threads(self) -> None:
        self.assertTrue(IGNORE_UNVERIFIED_DEVICES)
        captured: dict[str, object] = {}

        class Fake:
            async def room_send(
                self,
                room_id: str,
                message_type: str,
                content: dict,
                **kwargs: object,
            ) -> SimpleNamespace:
                captured["room_id"] = room_id
                captured["message_type"] = message_type
                captured["content"] = content
                captured["kwargs"] = kwargs
                return SimpleNamespace(event_id="$new")

        event_id = await send_thread_reply(Fake(), "!r:example.com", "hi", "$root", "$src")  # type: ignore[arg-type]
        self.assertEqual(event_id, "$new")
        self.assertEqual(captured["kwargs"], {"ignore_unverified_devices": True})
        content = captured["content"]
        assert isinstance(content, dict)
        self.assertEqual(content["m.relates_to"]["event_id"], "$root")
        self.assertEqual(content["m.relates_to"]["m.in_reply_to"]["event_id"], "$src")


class _MegolmClient:
    def __init__(self, *, olm: object | None = "present", boom: bool = False) -> None:
        self.olm = object() if olm == "present" else olm
        self.boom = boom
        self.requested = 0

    async def request_room_key(self, event: object) -> None:
        self.requested += 1
        if self.boom:
            raise RuntimeError("key server down")


class MegolmSkipTest(unittest.IsolatedAsyncioTestCase):
    def _bridge(self, client: _MegolmClient) -> MatrixBridge:
        config = parse_config_dict({})
        webhook = WebhookClient("http://localhost/hook", "s", bearer=False, session=None)  # type: ignore[arg-type]
        return MatrixBridge(config, client, webhook, started_ms=0)  # type: ignore[arg-type]

    async def test_one_warning_and_one_key_request(self) -> None:
        client = _MegolmClient()
        bridge = self._bridge(client)
        event = SimpleNamespace(event_id="$enc", room_id="!r:example.com")
        room = SimpleNamespace(room_id="!r:example.com")
        with self.assertLogs("matrix_grok.matrix", level="WARNING") as logs:
            await bridge.on_megolm(room, event)  # type: ignore[arg-type]
            await bridge.on_megolm(room, event)  # type: ignore[arg-type]
        warnings = [line for line in logs.output if "could not decrypt" in line]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(client.requested, 1)

    async def test_key_request_failure_does_not_raise(self) -> None:
        client = _MegolmClient(boom=True)
        bridge = self._bridge(client)
        event = SimpleNamespace(event_id="$enc", room_id="!r:example.com")
        room = SimpleNamespace(room_id="!r:example.com")
        with self.assertLogs("matrix_grok.matrix", level="WARNING"):
            await bridge.on_megolm(room, event)  # type: ignore[arg-type]
        self.assertEqual(client.requested, 1)

    async def test_encryption_off_skips_the_key_request(self) -> None:
        client = _MegolmClient(olm=None)
        bridge = self._bridge(client)
        event = SimpleNamespace(event_id="$enc", room_id="!r:example.com")
        room = SimpleNamespace(room_id="!r:example.com")
        with self.assertLogs("matrix_grok.matrix", level="WARNING"):
            await bridge.on_megolm(room, event)  # type: ignore[arg-type]
        self.assertEqual(client.requested, 0)


if __name__ == "__main__":
    unittest.main()

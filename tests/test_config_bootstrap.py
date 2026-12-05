"""First start writes config and stops. A finished file is allowed to run."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from matrix_grok import __app_name__, __version__
from matrix_grok.config import bootstrap, parse_bind, parse_config_dict, write_default_config
from matrix_grok.default_config import DEFAULT_CONFIG_YAML


def _ready_text(text: str) -> str:
    text = text.replace("https://synapse.example.com", "http://synapse:8008")
    text = text.replace("@user:example.com", "@user:myserver.test")
    text = text.replace("https://agent.example.com/webhook", "http://agent:8080/hook")
    text = text.replace("access_token: replace-me", "access_token: token-value")
    text = text.replace("secret: replace-me", "secret: webhook-secret", 1)
    text = text.replace("secret: replace-me", "secret: callback-secret", 1)
    return text


class BootstrapTest(unittest.TestCase):
    def test_names_and_version(self) -> None:
        self.assertEqual(__app_name__, "matrix-grok")
        self.assertEqual(__version__, "0.2.0")

    def test_default_text_uses_placeholders(self) -> None:
        self.assertIn("homeserver:", DEFAULT_CONFIG_YAML)
        self.assertIn("https://synapse.example.com", DEFAULT_CONFIG_YAML)
        self.assertIn("https://agent.example.com/webhook", DEFAULT_CONFIG_YAML)
        self.assertIn("a newline, and the limit as sent", DEFAULT_CONFIG_YAML)
        self.assertNotIn("raw query", DEFAULT_CONFIG_YAML)
        self.assertIn("@user:example.com", DEFAULT_CONFIG_YAML)
        self.assertIn('token: "@grok"', DEFAULT_CONFIG_YAML)
        self.assertIn("X-Hub-Signature-256", DEFAULT_CONFIG_YAML)
        self.assertIn("authorization_bearer: false", DEFAULT_CONFIG_YAML)
        self.assertIn("bind: 0.0.0.0:29400", DEFAULT_CONFIG_YAML)
        self.assertIn("store_path: crypto", DEFAULT_CONFIG_YAML)
        self.assertNotIn("\u2014", DEFAULT_CONFIG_YAML)
        self.assertNotIn("syt_", DEFAULT_CONFIG_YAML)

    def test_first_run_writes_config_and_exits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = bootstrap(data_dir=tmp)
            self.assertTrue(result.created_config)
            self.assertTrue(result.exit_after)
            path = Path(tmp) / "config.yaml"
            self.assertTrue(path.is_file())
            self.assertEqual(path.read_text(encoding="utf-8"), DEFAULT_CONFIG_YAML)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_unedited_file_does_not_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            write_default_config(Path(tmp) / "config.yaml")
            result = bootstrap(data_dir=tmp)
            self.assertFalse(result.created_config)
            self.assertTrue(result.exit_after)
            blob = "\n".join(result.messages)
            self.assertIn("access_token", blob)
            self.assertIn("example.com", blob)

    def test_edited_file_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            write_default_config(path)
            path.write_text(_ready_text(path.read_text(encoding="utf-8")), encoding="utf-8")
            result = bootstrap(data_dir=tmp)
            self.assertFalse(result.exit_after)
            self.assertEqual(result.config.account.user_id, "@user:myserver.test")
            self.assertEqual(result.config.homeserver.address, "http://synapse:8008")
            self.assertEqual(result.config.account.access_token, "token-value")
            self.assertEqual(result.config.webhook.secret, "webhook-secret")
            self.assertEqual(result.config.callback.secret, "callback-secret")
            self.assertFalse(result.config.webhook.authorization_bearer)
            self.assertEqual(result.config.callback_port, 29400)
            self.assertEqual(result.config.store_path, Path(tmp).resolve() / "crypto")

    def test_bearer_flag_and_allow_list(self) -> None:
        cfg = parse_config_dict(
            {
                "webhook": {"authorization_bearer": True, "secret": "s", "url": "http://localhost/h"},
                "rooms": {"allow": ["!r:example.com"]},
                "encryption": {"enabled": False, "store_path": "keys"},
            }
        )
        self.assertTrue(cfg.webhook.authorization_bearer)
        self.assertEqual(cfg.rooms.allow, ["!r:example.com"])
        self.assertFalse(cfg.encryption.enabled)
        self.assertEqual(cfg.trigger.token, "@grok")

    def test_bad_bind_stops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            write_default_config(path)
            text = _ready_text(path.read_text(encoding="utf-8")).replace(
                "bind: 0.0.0.0:29400",
                "bind: nope",
            )
            path.write_text(text, encoding="utf-8")
            result = bootstrap(data_dir=tmp)
            self.assertTrue(result.exit_after)
            self.assertIn("host:port", "\n".join(result.messages))

    def test_parse_bind(self) -> None:
        self.assertEqual(parse_bind("0.0.0.0:29400"), ("0.0.0.0", 29400))
        self.assertEqual(parse_bind("[::]:29400"), ("::", 29400))


if __name__ == "__main__":
    unittest.main()

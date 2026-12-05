"""compose.yaml publishes the callback and shows a Traefik example."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = (ROOT / "compose.yaml").read_text(encoding="utf-8")
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")


class ComposeTest(unittest.TestCase):
    def test_restart_and_data_mount(self) -> None:
        self.assertIn("restart: on-failure", COMPOSE)
        self.assertIn("./data:/data", COMPOSE)
        self.assertIn("MATRIX_GROK_DATA: /data", COMPOSE)

    def test_external_network_and_published_port(self) -> None:
        self.assertIn("external: true", COMPOSE)
        self.assertIn("29400:29400", COMPOSE)
        self.assertIn('expose:\n      - "29400"', COMPOSE)
        self.assertIn("name: homeserver", COMPOSE)

    def test_traefik_example_uses_placeholders(self) -> None:
        self.assertIn("Host(`matrix-grok.example.com`)", COMPOSE)
        self.assertIn("traefik.http.routers.matrix-grok.service=matrix-grok", COMPOSE)
        self.assertIn(
            "traefik.http.services.matrix-grok.loadbalancer.server.port=29400",
            COMPOSE,
        )
        self.assertIn("tls.certresolver=example-resolver", COMPOSE)

    def test_image_name_is_configurable(self) -> None:
        self.assertIn("image: ${MATRIX_GROK_IMAGE:-matrix-grok:local}", COMPOSE)
        self.assertIn("build: .", COMPOSE)

    def test_image_healthcheck_port(self) -> None:
        self.assertIn("29400/health", DOCKERFILE)
        self.assertIn("vodozemac", DOCKERFILE)
        self.assertIn("MATRIX_GROK_DATA=/data", DOCKERFILE)


if __name__ == "__main__":
    unittest.main()

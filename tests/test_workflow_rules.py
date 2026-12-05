"""Rules about the Docker publish workflow that a later edit must not undo."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "docker.yml"


class DockerLatestTagTest(unittest.TestCase):
    """A version tag must never move :latest.

    Tag jobs finish out of order, and the last one would own it.
    """

    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.rules = [
            ln.strip() for ln in self.text.splitlines() if "value=latest" in ln or "type=raw" in ln
        ]

    def test_automatic_latest_is_off(self) -> None:
        # latest=auto tags :latest for every semver release.
        self.assertRegex(self.text, r"flavor:\s*\|\s*\n\s*latest=false")

    def test_latest_only_from_the_default_branch(self) -> None:
        latest = [rule for rule in self.rules if "value=latest" in rule]
        self.assertEqual(len(latest), 1, "exactly one rule may publish :latest")
        self.assertTrue(re.search(r"enable=\{\{is_default_branch\}\}", latest[0]), latest[0])

    def test_no_other_rule_can_publish_latest(self) -> None:
        for line in self.text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or "value=latest" in stripped:
                continue
            self.assertNotIn(":latest", stripped.replace("`:latest`", ""), stripped)

    def test_image_name(self) -> None:
        self.assertIn("IMAGE_NAME: matrix-grok", self.text)
        self.assertIn("linux/amd64,linux/arm64", self.text)

    def test_ghcr_uses_the_same_tags(self) -> None:
        self.assertIn("packages: write", self.text)
        self.assertIn("registry: ghcr.io", self.text)
        self.assertIn("username: ${{ github.actor }}", self.text)
        self.assertIn("password: ${{ secrets.GITHUB_TOKEN }}", self.text)
        self.assertIn("ghcr.io/${{ github.repository }}", self.text)
        self.assertIn("${{ steps.hub.outputs.image }}", self.text)
        hub = self.text.index("Log in to Docker Hub")
        ghcr = self.text.index("Log in to GHCR")
        build = self.text.index("Build and push")
        self.assertLess(hub, ghcr)
        self.assertLess(ghcr, build)


if __name__ == "__main__":
    unittest.main()

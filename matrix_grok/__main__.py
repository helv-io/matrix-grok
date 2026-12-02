"""Entrypoint: python -m matrix_grok"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from matrix_grok import __app_name__, __version__
from matrix_grok.config import load_config


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog=__app_name__,
        description="Relay your own Matrix trigger messages to a webhook and post the reply back.",
    )
    parser.add_argument(
        "-c",
        "--config",
        help="Path to config.yaml (default: $MATRIX_GROK_DATA/config.yaml or ./data/config.yaml)",
    )
    parser.add_argument(
        "-d",
        "--data-dir",
        help="Data directory (default: $MATRIX_GROK_DATA, /data in Docker, or ./data)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{__app_name__} {__version__}",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    config = load_config(path=args.config, data_dir=args.data_dir)

    logging.basicConfig(
        level=getattr(logging, config.logging.level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    log = logging.getLogger("matrix_grok")
    log.info("%s %s starting", __app_name__, __version__)
    log.info(
        "homeserver=%s user=%s data=%s encryption=%s",
        config.homeserver.address,
        config.account.user_id,
        config.data_dir,
        config.encryption.enabled,
    )

    from matrix_grok.service import run

    try:
        asyncio.run(run(config))
    except KeyboardInterrupt:
        log.info("shutting down")
        sys.exit(0)
    except Exception:
        log.exception("fatal error")
        sys.exit(1)


if __name__ == "__main__":
    main()

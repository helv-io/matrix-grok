"""Data directory, documented config.yaml, and the second-start checks."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

from matrix_grok.default_config import DEFAULT_CONFIG_YAML
from matrix_grok.errors import OperatorError

_PLACEHOLDERS = {"", "replace-me", "replace_me", "changeme", "generate", "null", "none"}


@dataclass
class HomeserverConfig:
    address: str = "https://synapse.example.com"


@dataclass
class AccountConfig:
    user_id: str = "@user:example.com"
    access_token: str = "replace-me"
    device_id: str = ""


@dataclass
class TriggerConfig:
    token: str = "@grok"


@dataclass
class WebhookConfig:
    url: str = "https://grok-bot.example.com/webhook"
    secret: str = "replace-me"
    authorization_bearer: bool = False


@dataclass
class CallbackConfig:
    bind: str = "0.0.0.0:29400"
    secret: str = "replace-me"


@dataclass
class ContextConfig:
    secret: str = "replace-me"


@dataclass
class RoomsConfig:
    allow: list[str] = field(default_factory=list)


@dataclass
class EncryptionConfig:
    enabled: bool = True
    store_path: str = "crypto"


@dataclass
class LoggingConfig:
    level: str = "INFO"


@dataclass
class AppConfig:
    homeserver: HomeserverConfig = field(default_factory=HomeserverConfig)
    account: AccountConfig = field(default_factory=AccountConfig)
    trigger: TriggerConfig = field(default_factory=TriggerConfig)
    webhook: WebhookConfig = field(default_factory=WebhookConfig)
    callback: CallbackConfig = field(default_factory=CallbackConfig)
    context: ContextConfig = field(default_factory=ContextConfig)
    rooms: RoomsConfig = field(default_factory=RoomsConfig)
    encryption: EncryptionConfig = field(default_factory=EncryptionConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)

    data_dir: Path = field(default_factory=lambda: Path("data"))
    config_path: Path = field(default_factory=lambda: Path("data/config.yaml"))

    def resolve_path(self, value: str | Path) -> Path:
        path = Path(value)
        if path.is_absolute():
            return path
        return (self.data_dir / path).resolve()

    @property
    def store_path(self) -> Path:
        return self.resolve_path(self.encryption.store_path)

    @property
    def pickle_key_path(self) -> Path:
        return self.store_path / "pickle.key"

    @property
    def context_enabled(self) -> bool:
        """GET /context is served only with a real secret. A placeholder keeps it off."""
        return not _placeholder(self.context.secret)

    @property
    def callback_host(self) -> str:
        return parse_bind(self.callback.bind)[0]

    @property
    def callback_port(self) -> int:
        return parse_bind(self.callback.bind)[1]


@dataclass
class BootstrapResult:
    config: AppConfig
    created_config: bool = False
    exit_after: bool = False
    messages: list[str] = field(default_factory=list)


def default_data_dir() -> Path:
    env = os.environ.get("MATRIX_GROK_DATA", "").strip()
    if env:
        return Path(env)
    if Path("/data").is_dir() or os.environ.get("MATRIX_GROK_DOCKER") == "1":
        return Path("/data")
    return Path("data")


def resolve_paths(
    config_file: str | Path | None = None,
    data_dir: str | Path | None = None,
) -> tuple[Path, Path]:
    if config_file:
        cfg = Path(config_file).expanduser().resolve()
        return cfg.parent, cfg
    ddir = Path(data_dir).expanduser().resolve() if data_dir else default_data_dir().resolve()
    return ddir, ddir / "config.yaml"


def parse_bind(value: str) -> tuple[str, int]:
    raw = (value or "").strip()
    if raw.startswith("[") and "]:" in raw:
        host, port_s = raw[1:].split("]:", 1)
    else:
        if ":" not in raw:
            raise OperatorError(f"callback.bind must be host:port, got {raw!r}")
        host, port_s = raw.rsplit(":", 1)
    host = host.strip()
    if not host:
        raise OperatorError("callback.bind is missing a host")
    try:
        port = int(port_s)
    except ValueError as exc:
        raise OperatorError(f"callback.bind port is not an integer: {port_s!r}") from exc
    if not 1 <= port <= 65535:
        raise OperatorError(f"callback.bind port is out of range: {port}")
    return host, port


def _merge(dc_cls: type, data: dict[str, Any] | None) -> Any:
    if not data:
        return dc_cls()
    known = {item.name for item in fields(dc_cls)}
    kwargs: dict[str, Any] = {}
    for key, value in data.items():
        if key in known:
            kwargs[key] = value
    return dc_cls(**kwargs)


def _as_bool(value: Any, default: bool, label: str) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise OperatorError(f"{label} must be true or false")


def _as_str_list(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise OperatorError(f"{label} must be a list of strings")
    return list(value)


def parse_config_dict(raw: dict[str, Any] | None) -> AppConfig:
    raw = raw or {}
    account = _merge(AccountConfig, raw.get("account"))
    account.user_id = (account.user_id or "").strip()
    account.access_token = (account.access_token or "").strip()
    account.device_id = (account.device_id or "").strip()

    webhook = _merge(WebhookConfig, raw.get("webhook"))
    webhook.url = (webhook.url or "").strip()
    webhook.secret = webhook.secret or ""
    webhook_raw = raw.get("webhook") or {}
    webhook.authorization_bearer = _as_bool(
        webhook_raw.get("authorization_bearer"),
        False,
        "webhook.authorization_bearer",
    )

    callback = _merge(CallbackConfig, raw.get("callback"))
    callback.bind = (callback.bind or "").strip() or "0.0.0.0:29400"
    callback.secret = callback.secret or ""

    context = _merge(ContextConfig, raw.get("context"))
    context.secret = context.secret or ""

    rooms = _merge(RoomsConfig, raw.get("rooms"))
    rooms.allow = _as_str_list((raw.get("rooms") or {}).get("allow"), "rooms.allow")

    encryption = _merge(EncryptionConfig, raw.get("encryption"))
    encryption_raw = raw.get("encryption") or {}
    encryption.enabled = _as_bool(
        encryption_raw.get("enabled"),
        True,
        "encryption.enabled",
    )
    encryption.store_path = (encryption.store_path or "crypto").strip() or "crypto"

    homeserver = _merge(HomeserverConfig, raw.get("homeserver"))
    homeserver.address = (homeserver.address or "").strip().rstrip("/")

    trigger = _merge(TriggerConfig, raw.get("trigger"))
    trigger.token = trigger.token or ""

    logging_cfg = _merge(LoggingConfig, raw.get("logging"))
    logging_cfg.level = (logging_cfg.level or "INFO").strip().upper()

    return AppConfig(
        homeserver=homeserver,
        account=account,
        trigger=trigger,
        webhook=webhook,
        callback=callback,
        context=context,
        rooms=rooms,
        encryption=encryption,
        logging=logging_cfg,
    )


def _placeholder(value: str) -> bool:
    return (value or "").strip().lower() in _PLACEHOLDERS


def _mxid(value: str) -> bool:
    if not value.startswith("@") or value.count(":") != 1:
        return False
    local, domain = value[1:].split(":", 1)
    return bool(local) and bool(domain) and " " not in value


def config_problems(cfg: AppConfig) -> list[str]:
    """Reasons this file is not ready to sync. Empty means run."""
    problems: list[str] = []
    address = cfg.homeserver.address
    if not address.startswith(("http://", "https://")):
        problems.append("homeserver.address must be an http or https URL")
    elif "example.com" in address:
        problems.append("homeserver.address still points at example.com")

    if not _mxid(cfg.account.user_id):
        problems.append("account.user_id must look like @user:example.com")
    elif cfg.account.user_id.endswith(":example.com"):
        problems.append("account.user_id is still the example.com placeholder")

    if _placeholder(cfg.account.access_token):
        problems.append("account.access_token is still a placeholder")
    if not cfg.trigger.token.strip():
        problems.append("trigger.token is empty")

    url = cfg.webhook.url
    if not url.startswith(("http://", "https://")):
        problems.append("webhook.url must be an http or https URL")
    elif "example.com" in url:
        problems.append("webhook.url still points at example.com")
    if _placeholder(cfg.webhook.secret):
        problems.append("webhook.secret is still a placeholder")
    if _placeholder(cfg.callback.secret):
        problems.append("callback.secret is still a placeholder")
    try:
        parse_bind(cfg.callback.bind)
    except OperatorError as exc:
        problems.append(str(exc))
    if cfg.logging.level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        problems.append(f"logging.level {cfg.logging.level!r} is not a log level")
    return problems


def write_default_config(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DEFAULT_CONFIG_YAML, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_yaml_file(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle) or {}
    if not isinstance(loaded, dict):
        raise OperatorError(f"{path} must be a YAML mapping")
    return loaded


def bootstrap(
    config_file: str | Path | None = None,
    data_dir: str | Path | None = None,
) -> BootstrapResult:
    """Create a missing config and stop, or check an existing one.

    Exit-after is how the first start (and an unedited file) avoids a
    Docker restart loop: the process ends 0 until the file is ready.
    """
    ddir, config_path = resolve_paths(config_file, data_dir)
    ddir.mkdir(parents=True, exist_ok=True)
    messages: list[str] = []

    if not config_path.is_file():
        write_default_config(config_path)
        cfg = parse_config_dict({})
        cfg.data_dir = ddir
        cfg.config_path = config_path
        messages.append(f"Wrote {config_path}")
        messages.append(
            "Edit homeserver.address, account.user_id, account.access_token, "
            "webhook.url, webhook.secret, and callback.secret, then start again."
        )
        return BootstrapResult(
            config=cfg,
            created_config=True,
            exit_after=True,
            messages=messages,
        )

    try:
        cfg = parse_config_dict(load_yaml_file(config_path))
    except (OperatorError, yaml.YAMLError) as exc:
        cfg = parse_config_dict({})
        cfg.data_dir = ddir
        cfg.config_path = config_path
        messages.append(f"Config invalid: {exc}")
        messages.append(f"Edit {config_path} and start again.")
        return BootstrapResult(config=cfg, exit_after=True, messages=messages)

    cfg.data_dir = ddir
    cfg.config_path = config_path
    problems = config_problems(cfg)
    if problems:
        for problem in problems:
            messages.append(f"Config incomplete: {problem}")
        messages.append(f"Edit {config_path} and start again.")
        return BootstrapResult(config=cfg, exit_after=True, messages=messages)

    return BootstrapResult(config=cfg, exit_after=False, messages=messages)


def load_config(
    path: str | Path | None = None,
    *,
    data_dir: str | Path | None = None,
) -> AppConfig:
    """Load config. Exits 0 when the operator still has to edit the file."""
    result = bootstrap(config_file=path, data_dir=data_dir)
    for message in result.messages:
        print(message, file=sys.stderr)
    if result.exit_after:
        sys.exit(0)
    return result.config

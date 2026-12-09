"""Configuration loading and settings classes."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from dotenv import load_dotenv
from loguru import logger

_ENV_PREFIX = "AGENT_HUB_"

_TRUE_WORDS = {"1", "true", "yes", "on"}
_FALSE_WORDS = {"0", "false", "no", "off"}


def config_bool(value: Any, default: bool, *, key: str) -> bool:
    """Read an on/off config value that may have arrived as a string.

    Environment overrides land in the config dict as raw strings, and
    ``bool("false")`` is True: ``AGENT_HUB_LLM_FREE_ONLY=false`` used to leave
    free mode on. YAML booleans, 0/1, and the usual words are accepted; a blank
    or missing value means "not set" and gives ``default``. Anything else is
    refused rather than guessed at, since these flags gate spend and models.

    Args:
        value: The raw value from the config dict.
        default: Returned when the value is missing or blank.
        key: Dotted config key, named in the error for an unreadable value.

    Returns:
        The parsed flag.

    Raises:
        ValueError: If the value is not recognisably on or off.
    """
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        word = value.strip().lower()
        if not word:
            return default
        if word in _TRUE_WORDS:
            return True
        if word in _FALSE_WORDS:
            return False
    raise ValueError(
        f"{key}: {value!r} is not an on/off value; use true/false, yes/no, on/off or 1/0"
    )


@dataclass
class ServerConfig:
    host: str = "0.0.0.0"
    ws_port: int = 8000
    http_port: int = 8003
    dashboard_port: int = 8001
    # Port for the page-agent MCP bridge (SSE-down / POST-up JSON-RPC). Defaults
    # to the dashboard port so the browser page connects same-origin; set to a
    # dedicated value (e.g. 8004) to isolate it as its own trust boundary.
    mcp_bridge_port: int = 8001
    websocket: str = ""
    timezone_offset: int = -8
    timezone: str = ""
    # Hosting controls. Declared here so _apply_env_overrides resolves them as
    # flat server keys — AGENT_HUB_SERVER_DASHBOARD_PASSWORD → server.dashboard_password
    # rather than nesting into server.dashboard.password.
    dashboard_username: str = "admin"
    dashboard_password: str = ""
    # When both are set, dashboard requests must carry a valid signed
    # Cloudflare Access assertion for this team and application.
    dashboard_access_team_domain: str = ""
    dashboard_access_audience: str = ""
    # Comma-separated verified emails granted admin during provisioning/login.
    dashboard_admin_emails: str = ""
    enrollment_token: str = ""
    # Whether /agent/pair/start also demands the enrollment token. Off by
    # default: a pairing attempt grants nothing until a person types its code,
    # and attempts are rate-limited, so robots on a public hub pair with no
    # shared secret. Turn on to stop strangers from even queueing attempts.
    pairing_requires_enrollment_token: bool = False
    # Role given to a Cloudflare Access identity the hub has never seen. The
    # Access policy is the guest list; this decides what being on it means.
    # "viewer" keeps the cautious default (read the dashboard, press nothing);
    # "operator" suits an event where everyone admitted is a builder.
    # "admin" is refused here — name bootstrap admins explicitly instead.
    dashboard_default_role: str = "viewer"
    # Page agents are made by known users: registration needs a verified
    # Cloudflare Access identity. A hub without Access has no users to tell
    # apart, so its page agents are refused unless this is on, in which case
    # they all belong to a shared "local" owner.
    page_agents_allow_anonymous: bool = False
    dashboard_image_root: str = "data/images"
    dashboard_allowed_origins: str = ""
    allowed_hosts: str = ""
    # Comma-separated IPs/CIDRs of reverse proxies in front of the device
    # endpoints. When a request's socket peer matches, X-Forwarded-For is
    # trusted for the client IP; empty (LAN-first) always uses the socket peer.
    trusted_proxies: str = ""
    image_token: str = ""
    # Directory to capture ASR input audio into. Empty disables capture; it
    # records everything said to a device, so it is off by default.
    debug_audio_dir: str = ""
    heartbeat_interval_seconds: int = 60
    heartbeat_timeout_seconds: int = 180


@dataclass
class RegistryConfig:
    db_path: str = "data/registry.db"


_TOP_LEVEL_CONFIGS = {
    "server": ServerConfig,
    "registry": RegistryConfig,
}


# Leaf keys containing an underscore that live in sections with no dataclass.
# The generic rule assumes the first token after the section is a sub-section
# name, which is right for `llm.openai.api_key` and wrong for `llm.free_only`:
# AGENT_HUB_LLM_FREE_ONLY silently became `llm.free.only` and was ignored.
# Anything listed here is treated as one leaf instead.
_FLAT_LEAF_KEYS: dict[str, set[str]] = {
    "llm": {"free_only", "default_provider", "vision_model"},
    "tts": {"default_provider"},
    "asr": {"default_provider"},
    "vad": {"default_provider"},
    "skills": {"fetch_allowed_domains"},
}


def _section_leaf_keys(section: str) -> set[str]:
    config_cls = _TOP_LEVEL_CONFIGS.get(section)
    if config_cls is None or not is_dataclass(config_cls):
        return set()
    return {field.name for field in fields(config_cls)}


def _apply_env_overrides(config: dict[str, Any]) -> dict[str, Any]:
    """Apply AGENT_HUB_<SECTION>_<KEY> environment variables onto config dict.

    Known top-level sections resolve against their dataclass field names so
    underscored leaves survive intact: AGENT_HUB_SERVER_WS_PORT → server.ws_port.
    Provider-style sections remain three-level:
    AGENT_HUB_LLM_OPENAI_API_KEY → llm.openai.api_key.
    """
    for env_key, value in os.environ.items():
        if not env_key.startswith(_ENV_PREFIX):
            continue
        tokens = env_key[len(_ENV_PREFIX) :].lower().split("_")
        if len(tokens) < 2:
            continue

        section = tokens[0]
        tail = tokens[1:]
        section_keys = _section_leaf_keys(section) | _FLAT_LEAF_KEYS.get(section, set())
        flat_key = "_".join(tail)

        if flat_key in section_keys:
            parts = [section, flat_key]
        elif len(tail) >= 2:
            parts = [section, tail[0], "_".join(tail[1:])]
        else:
            parts = [section, tail[0]]

        target: dict[str, Any] = config
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = value
    return config


@dataclass
class Settings:
    """Top-level application settings derived from .config.yaml + env overrides."""

    server: ServerConfig = field(default_factory=ServerConfig)
    registry: RegistryConfig = field(default_factory=RegistryConfig)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, config: dict[str, Any]) -> Settings:
        """Build Settings from a config dict (already env-overridden).

        Args:
            config: Raw config dict, typically from load_config().

        Returns:
            Populated Settings instance.
        """
        srv = config.get("server", {})
        reg = config.get("registry", {})
        return cls(
            server=ServerConfig(
                host=str(srv.get("host", "0.0.0.0")),
                ws_port=int(srv.get("ws_port", 8000)),
                http_port=int(srv.get("http_port", 8003)),
                dashboard_port=int(srv.get("dashboard_port", 8001)),
                mcp_bridge_port=int(srv.get("mcp_bridge_port", 8001)),
                websocket=str(srv.get("websocket", "")),
                timezone_offset=int(srv.get("timezone_offset", -8)),
                timezone=str(srv.get("timezone", "")),
                dashboard_username=str(srv.get("dashboard_username", "admin")),
                dashboard_password=str(srv.get("dashboard_password", "")),
                dashboard_access_team_domain=str(srv.get("dashboard_access_team_domain", "")),
                dashboard_access_audience=str(srv.get("dashboard_access_audience", "")),
                dashboard_admin_emails=str(srv.get("dashboard_admin_emails", "")),
                enrollment_token=str(srv.get("enrollment_token", "")),
                pairing_requires_enrollment_token=config_bool(
                    srv.get("pairing_requires_enrollment_token"),
                    False,
                    key="server.pairing_requires_enrollment_token",
                ),
                dashboard_default_role=str(srv.get("dashboard_default_role", "viewer")),
                page_agents_allow_anonymous=config_bool(
                    srv.get("page_agents_allow_anonymous"),
                    False,
                    key="server.page_agents_allow_anonymous",
                ),
                dashboard_image_root=str(srv.get("dashboard_image_root", "data/images")),
                dashboard_allowed_origins=str(srv.get("dashboard_allowed_origins", "")),
                allowed_hosts=str(srv.get("allowed_hosts", "")),
                trusted_proxies=str(srv.get("trusted_proxies", "")),
                image_token=str(srv.get("image_token", "")),
                debug_audio_dir=str(srv.get("debug_audio_dir", "")),
                heartbeat_interval_seconds=int(srv.get("heartbeat_interval_seconds", 60)),
                heartbeat_timeout_seconds=int(srv.get("heartbeat_timeout_seconds", 180)),
            ),
            registry=RegistryConfig(
                db_path=str(reg.get("db_path", "data/registry.db")),
            ),
            raw=config,
        )


_warned_missing: set[str] = set()


def load_config(path: Path | None = None) -> dict[str, Any]:
    """Load YAML config and apply environment variable overrides.

    Args:
        path: Path to .config.yaml. Defaults to data/.config.yaml.

    Returns:
        Config dict ready to pass to Settings.from_dict().
    """
    load_dotenv()  # loads .env if present, no-op otherwise

    if path is None:
        path = Path("data/.config.yaml")

    if not path.exists():
        # Config is often env-only (the droplet); say so once, not on every load.
        if str(path) not in _warned_missing:
            _warned_missing.add(str(path))
            logger.warning(f"Config file {path} not found — using defaults and env vars")
        config: dict[str, Any] = {}
    else:
        with path.open() as f:
            config = yaml.safe_load(f) or {}

    return _apply_env_overrides(config)


def load_settings(path: Path | None = None) -> Settings:
    """Convenience: load config and return a Settings object.

    Args:
        path: Optional path to .config.yaml.

    Returns:
        Settings instance.
    """
    return Settings.from_dict(load_config(path))


def resolve_timezone(name: str = "", offset_hours: int = 0) -> tzinfo:
    """The server's display timezone.

    An IANA name (``America/New_York``) is preferred — it handles DST. An
    unknown or blank name falls back to the fixed ``offset_hours``.
    """
    name = (name or "").strip()
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return timezone(timedelta(hours=offset_hours))


def configured_timezone() -> tzinfo:
    """``resolve_timezone`` for the current settings (config + env)."""
    srv = load_settings().server
    return resolve_timezone(srv.timezone, srv.timezone_offset)


def to_local(dt: datetime, tz: tzinfo | None = None) -> datetime:
    """Convert a stored datetime to the display timezone.

    Datetimes persisted via SQLAlchemy ``func.now()`` come back naive and are
    UTC; a naive input is therefore assumed UTC. ``tz`` defaults to
    :func:`configured_timezone`.
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(tz or configured_timezone())

"""Central browser automation configuration.

The document lives in ``config/browser.yaml``. Every value is validated here so
that a wrong setting fails at load time with a clear message instead of a broken
browser session later. Firefox is the only accepted engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from core.exceptions import ConfigurationError

SUPPORTED_ENGINES: Tuple[str, ...] = ("firefox",)
REJECTED_ENGINES: Tuple[str, ...] = (
    "chrome",
    "chrome-headless-shell",
    "chromium",
    "chromedriver",
    "edge",
    "msedge",
    "safari",
    "webview2",
)
BIDI_MODES: Tuple[str, ...] = ("auto", "on", "off")
GECKODRIVER_LOG_LEVELS: Tuple[str, ...] = ("off", "warn", "info", "debug")


def _fail(message: str) -> ConfigurationError:
    return ConfigurationError(f"browser.yaml: {message}")


def _as_bool(value: Any, name: str, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise _fail(f"{name} must be a boolean, got {value!r}")


def _as_int(value: Any, name: str, default: int, *, minimum: int, maximum: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        raise _fail(f"{name} must be an integer, got a boolean")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise _fail(f"{name} must be an integer, got {value!r}") from exc
    if not minimum <= number <= maximum:
        raise _fail(f"{name} must be between {minimum} and {maximum}, got {number}")
    return number


def _as_text(value: Any, name: str, default: str, *, max_length: int = 400) -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise _fail(f"{name} must be a string")
    text = value.strip()
    if "\x00" in text or "\n" in text:
        raise _fail(f"{name} contains control characters")
    if len(text) > max_length:
        raise _fail(f"{name} exceeds {max_length} characters")
    return text


def _as_choice(value: Any, name: str, default: str, choices: Tuple[str, ...]) -> str:
    text = _as_text(value, name, default).lower()
    if text not in choices:
        raise _fail(f"{name} must be one of: {', '.join(choices)}")
    return text


def _as_mapping(value: Any, section: str) -> Mapping[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise _fail(f"'{section}' must be a mapping")
    return value


def _reject_unknown(section: str, data: Mapping[str, Any], allowed: Tuple[str, ...]) -> None:
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise _fail(
            f"unknown keys in '{section}': {', '.join(unknown)} "
            f"(allowed: {', '.join(allowed)})"
        )


@dataclass(frozen=True)
class FirefoxSettings:
    binary_path: str = "auto"
    headless: bool = True
    private_mode: bool = True
    window_size: str = "1280x900"
    user_agent: str = "HexStrike-BrowserAgent/7.0 (authorized assessment)"


@dataclass(frozen=True)
class GeckodriverSettings:
    path: str = "auto"
    auto_download: bool = False
    log_level: str = "warn"


@dataclass(frozen=True)
class SeleniumSettings:
    page_load_timeout: int = 30
    script_timeout: int = 30
    implicit_wait: int = 0


@dataclass(frozen=True)
class SessionSettings:
    isolated_profiles: bool = True
    max_sessions: int = 3
    cleanup_on_exit: bool = True
    idle_timeout: int = 900
    profile_root: str = ""


@dataclass(frozen=True)
class NetworkSettings:
    monitoring: bool = True
    use_webdriver_bidi: str = "auto"
    max_events: int = 500


@dataclass(frozen=True)
class BrowserSecuritySettings:
    restrict_to_authorized_scope: bool = True
    block_unapproved_external_navigation: bool = True
    require_approval_for_sensitive_actions: bool = True
    allow_private_networks: bool = True
    max_script_length: int = 4000
    navigation_timeout: int = 30


@dataclass(frozen=True)
class BrowserConfig:
    """Validated browser automation settings."""

    engine: str = "firefox"
    firefox: FirefoxSettings = field(default_factory=FirefoxSettings)
    geckodriver: GeckodriverSettings = field(default_factory=GeckodriverSettings)
    selenium: SeleniumSettings = field(default_factory=SeleniumSettings)
    session: SessionSettings = field(default_factory=SessionSettings)
    network: NetworkSettings = field(default_factory=NetworkSettings)
    security: BrowserSecuritySettings = field(default_factory=BrowserSecuritySettings)
    source: str = "defaults"

    @classmethod
    def from_dict(cls, document: Optional[Mapping[str, Any]], *, source: str = "browser.yaml") -> "BrowserConfig":
        document = document or {}
        if not isinstance(document, Mapping):
            raise _fail("top level must be a mapping")
        payload = document.get("browser", document)
        payload = _as_mapping(payload, "browser")
        _reject_unknown(
            "browser",
            payload,
            ("engine", "firefox", "geckodriver", "selenium", "session", "network", "security"),
        )

        engine = _as_choice(payload.get("engine"), "engine", "firefox", SUPPORTED_ENGINES + REJECTED_ENGINES)
        if engine in REJECTED_ENGINES:
            raise _fail(
                f"engine '{engine}' is not supported. This platform drives Firefox through "
                "GeckoDriver only; Chrome/Chromium are not a fallback."
            )

        firefox_raw = _as_mapping(payload.get("firefox"), "firefox")
        _reject_unknown("firefox", firefox_raw, ("binary_path", "headless", "private_mode",
                                                 "window_size", "user_agent"))
        firefox = FirefoxSettings(
            binary_path=_as_text(firefox_raw.get("binary_path"), "firefox.binary_path", "auto"),
            headless=_as_bool(firefox_raw.get("headless"), "firefox.headless", True),
            private_mode=_as_bool(firefox_raw.get("private_mode"), "firefox.private_mode", True),
            window_size=_as_text(firefox_raw.get("window_size"), "firefox.window_size", "1280x900"),
            user_agent=_as_text(firefox_raw.get("user_agent"), "firefox.user_agent",
                                "HexStrike-BrowserAgent/7.0 (authorized assessment)"),
        )

        gecko_raw = _as_mapping(payload.get("geckodriver"), "geckodriver")
        _reject_unknown("geckodriver", gecko_raw, ("path", "auto_download", "log_level"))
        geckodriver = GeckodriverSettings(
            path=_as_text(gecko_raw.get("path"), "geckodriver.path", "auto"),
            auto_download=_as_bool(gecko_raw.get("auto_download"), "geckodriver.auto_download", False),
            log_level=_as_choice(gecko_raw.get("log_level"), "geckodriver.log_level", "warn",
                                 GECKODRIVER_LOG_LEVELS),
        )

        selenium_raw = _as_mapping(payload.get("selenium"), "selenium")
        _reject_unknown("selenium", selenium_raw, ("page_load_timeout", "script_timeout", "implicit_wait"))
        selenium = SeleniumSettings(
            page_load_timeout=_as_int(selenium_raw.get("page_load_timeout"),
                                      "selenium.page_load_timeout", 30, minimum=1, maximum=600),
            script_timeout=_as_int(selenium_raw.get("script_timeout"),
                                   "selenium.script_timeout", 30, minimum=1, maximum=600),
            implicit_wait=_as_int(selenium_raw.get("implicit_wait"),
                                  "selenium.implicit_wait", 0, minimum=0, maximum=120),
        )

        session_raw = _as_mapping(payload.get("session"), "session")
        _reject_unknown("session", session_raw, ("isolated_profiles", "max_sessions",
                                                 "cleanup_on_exit", "idle_timeout", "profile_root"))
        session = SessionSettings(
            isolated_profiles=_as_bool(session_raw.get("isolated_profiles"),
                                       "session.isolated_profiles", True),
            max_sessions=_as_int(session_raw.get("max_sessions"), "session.max_sessions", 3,
                                 minimum=1, maximum=10),
            cleanup_on_exit=_as_bool(session_raw.get("cleanup_on_exit"),
                                     "session.cleanup_on_exit", True),
            idle_timeout=_as_int(session_raw.get("idle_timeout"), "session.idle_timeout", 900,
                                 minimum=60, maximum=86400),
            profile_root=_as_text(session_raw.get("profile_root"), "session.profile_root", ""),
        )

        network_raw = _as_mapping(payload.get("network"), "network")
        _reject_unknown("network", network_raw, ("monitoring", "use_webdriver_bidi", "max_events"))
        network = NetworkSettings(
            monitoring=_as_bool(network_raw.get("monitoring"), "network.monitoring", True),
            use_webdriver_bidi=_as_choice(network_raw.get("use_webdriver_bidi"),
                                          "network.use_webdriver_bidi", "auto", BIDI_MODES),
            max_events=_as_int(network_raw.get("max_events"), "network.max_events", 500,
                               minimum=1, maximum=5000),
        )

        security_raw = _as_mapping(payload.get("security"), "security")
        _reject_unknown(
            "security",
            security_raw,
            ("restrict_to_authorized_scope", "block_unapproved_external_navigation",
             "require_approval_for_sensitive_actions", "allow_private_networks",
             "max_script_length", "navigation_timeout"),
        )
        security = BrowserSecuritySettings(
            restrict_to_authorized_scope=_as_bool(
                security_raw.get("restrict_to_authorized_scope"),
                "security.restrict_to_authorized_scope", True),
            block_unapproved_external_navigation=_as_bool(
                security_raw.get("block_unapproved_external_navigation"),
                "security.block_unapproved_external_navigation", True),
            require_approval_for_sensitive_actions=_as_bool(
                security_raw.get("require_approval_for_sensitive_actions"),
                "security.require_approval_for_sensitive_actions", True),
            allow_private_networks=_as_bool(
                security_raw.get("allow_private_networks"),
                "security.allow_private_networks", True),
            max_script_length=_as_int(security_raw.get("max_script_length"),
                                      "security.max_script_length", 4000, minimum=64, maximum=20000),
            navigation_timeout=_as_int(security_raw.get("navigation_timeout"),
                                       "security.navigation_timeout", 30, minimum=1, maximum=600),
        )

        return cls(
            engine=engine,
            firefox=firefox,
            geckodriver=geckodriver,
            selenium=selenium,
            session=session,
            network=network,
            security=security,
            source=source,
        )

    @classmethod
    def load(cls, path: Optional[Path]) -> "BrowserConfig":
        """Load and validate a document. A missing file means defaults."""
        if path is None or not Path(path).exists():
            return cls(source=f"defaults ({path})" if path else "defaults")
        from config import load_yaml

        document = load_yaml(Path(path), required=True)
        return cls.from_dict(document, source=str(path))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "engine": self.engine,
            "firefox": dict(self.firefox.__dict__),
            "geckodriver": dict(self.geckodriver.__dict__),
            "selenium": dict(self.selenium.__dict__),
            "session": dict(self.session.__dict__),
            "network": dict(self.network.__dict__),
            "security": dict(self.security.__dict__),
            "source": self.source,
        }


__all__ = [
    "BIDI_MODES",
    "BrowserConfig",
    "BrowserSecuritySettings",
    "FirefoxSettings",
    "GeckodriverSettings",
    "NetworkSettings",
    "REJECTED_ENGINES",
    "SUPPORTED_ENGINES",
    "SeleniumSettings",
    "SessionSettings",
]

"""Selenium WebDriver factory for Firefox.

The factory never falls back to another browser. When a dependency is missing it
raises `BrowserUnavailable` with a hint instead of installing or downloading
anything, unless `geckodriver.auto_download` is explicitly enabled in config.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from config.browser import BrowserConfig
from core.exceptions import BrowserUnavailable

PROFILE_PREFS: Dict[str, Any] = {
    "app.update.auto": False,
    "app.update.enabled": False,
    "app.update.checkInstallTime": False,
    "browser.startup.page": 0,
    "browser.startup.homepage_override.mstone": "ignore",
    "browser.tabs.warnOnClose": False,
    "browser.formfill.enable": False,
    "datareporting.policy.dataSubmissionEnabled": False,
    "dom.push.enabled": False,
    "dom.webnotifications.enabled": False,
    "geo.enabled": False,
    "media.peerconnection.enabled": False,
    "network.dns.disablePrefetch": True,
    "network.prefetch-next": False,
    "toolkit.telemetry.enabled": False,
    "toolkit.telemetry.reportingpolicy.firstRun": False,
}


def selenium_version() -> Optional[str]:
    try:
        import selenium
    except ImportError:
        return None
    return getattr(selenium, "__version__", None)


def _import_webdriver() -> Tuple[Any, Any, Any]:
    try:
        from selenium import webdriver
        from selenium.webdriver.firefox.options import Options
        from selenium.webdriver.firefox.service import Service
    except ImportError as exc:
        raise BrowserUnavailable(
            "Selenium WebDriver is not installed, so browser automation is off. "
            "Install it with 'pip install selenium'.",
            details={"missing": ["selenium"], "hint": "pip install 'selenium>=4.15,<5'"},
        ) from exc
    return webdriver, Options, Service


def _apply_profile(options: Any, profile_dir: Optional[Path]) -> str:
    """Point Firefox at an isolated profile directory."""
    if profile_dir is None:
        for key, value in PROFILE_PREFS.items():
            options.set_preference(key, value)
        return "geckodriver-temporary"
    try:
        from selenium.webdriver.firefox.firefox_profile import FirefoxProfile

        profile = FirefoxProfile(str(profile_dir))
        for key, value in PROFILE_PREFS.items():
            profile.set_preference(key, value)
        options.profile = profile
        return "profile-object"
    except Exception:
        # Fall back to the command line profile switch when the API changes.
        options.add_argument("-profile")
        options.add_argument(str(profile_dir))
        for key, value in PROFILE_PREFS.items():
            options.set_preference(key, value)
        return "profile-argument"


def build_options(config: BrowserConfig, *, firefox_path: Optional[str],
                  profile_dir: Optional[Path], enable_bidi: bool) -> Tuple[Any, Dict[str, Any]]:
    _, Options, _ = _import_webdriver()
    options = Options()
    if firefox_path:
        options.binary_location = firefox_path
    if config.firefox.headless:
        options.add_argument("-headless")
    if config.firefox.private_mode:
        options.set_preference("browser.privatebrowsing.autostart", True)
    options.add_argument(f"--width={config.firefox.window_size.split('x')[0]}")
    options.add_argument(f"--height={config.firefox.window_size.split('x')[-1]}")
    options.set_preference("general.useragent.override", config.firefox.user_agent)
    # Client-side security inspection needs the console log and no certificate
    # prompt noise; it must not change the page behaviour itself.
    options.set_preference("security.csp.enable", True)
    profile_mode = _apply_profile(options, profile_dir)
    if enable_bidi:
        try:
            options.enable_bidi = True
        except Exception:  # older Selenium versions
            pass
    return options, {"profile_mode": profile_mode}


def _build(config: BrowserConfig, *, firefox_path: Optional[str], geckodriver_path: Optional[str],
           profile_dir: Optional[Path], enable_bidi: bool) -> Tuple[Any, Dict[str, Any]]:
    webdriver, Options, Service = _import_webdriver()
    options, meta = build_options(
        config, firefox_path=firefox_path, profile_dir=profile_dir, enable_bidi=enable_bidi
    )
    service_kwargs: Dict[str, Any] = {}
    if geckodriver_path:
        service_kwargs["executable_path"] = geckodriver_path
    elif not config.geckodriver.auto_download:
        raise BrowserUnavailable(
            "GeckoDriver was not found and automatic download is disabled. Install "
            "geckodriver, set browser.geckodriver.path in config/browser.yaml, or set "
            "browser.geckodriver.auto_download: true to accept the download.",
            details={"missing": ["geckodriver"], "auto_download": False},
        )
    else:
        # Explicit consent to let Selenium Manager fetch a matching driver.
        service_kwargs["env"] = {"SE_OFFLINE": "false"}
    service = Service(**service_kwargs)
    if config.geckodriver.log_level == "debug":
        service_args = ["--log", "debug"] if geckodriver_path else []
        if service_args:
            service.service_args = service_args
    driver = webdriver.Firefox(options=options, service=service)
    driver.set_page_load_timeout(config.selenium.page_load_timeout)
    try:
        driver.set_script_timeout(config.selenium.script_timeout)
    except Exception:
        meta["script_timeout_applied"] = False
    driver.implicitly_wait(config.selenium.implicit_wait)
    meta.update(
        {
            "enable_bidi": enable_bidi,
            "geckodriver_path": geckodriver_path,
            "firefox_path": firefox_path,
            "auto_download": config.geckodriver.auto_download,
            "page_load_timeout": config.selenium.page_load_timeout,
            "script_timeout": config.selenium.script_timeout,
            "implicit_wait": config.selenium.implicit_wait,
        }
    )
    return driver, meta


def create_driver(config: BrowserConfig, *, firefox_path: Optional[str],
                  geckodriver_path: Optional[str], profile_dir: Optional[Path] = None,
                  bidi_mode: str = "auto") -> Tuple[Any, Dict[str, Any]]:
    """Create a Firefox WebDriver.

    `bidi_mode` is `auto`, `on` or `off`. With `auto` a BiDi failure falls back
    to a plain WebDriver session and the metadata records the reason.
    """
    if not firefox_path:
        raise BrowserUnavailable(
            "Firefox was not found. Install Firefox or set browser.firefox.binary_path "
            "in config/browser.yaml.",
            details={"missing": ["firefox"]},
        )
    if bidi_mode == "off":
        return _build(config, firefox_path=firefox_path, geckodriver_path=geckodriver_path,
                      profile_dir=profile_dir, enable_bidi=False)
    try:
        return _build(config, firefox_path=firefox_path, geckodriver_path=geckodriver_path,
                      profile_dir=profile_dir, enable_bidi=True)
    except BrowserUnavailable:
        raise
    except Exception as exc:
        if bidi_mode == "on":
            raise BrowserUnavailable(
                f"WebDriver BiDi session could not be created: {type(exc).__name__}: {exc}"
            ) from exc
        driver, meta = _build(config, firefox_path=firefox_path,
                              geckodriver_path=geckodriver_path,
                              profile_dir=profile_dir, enable_bidi=False)
        meta["bidi_fallback"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        return driver, meta


def clean_profile_dir(profile_dir: Optional[Path]) -> Dict[str, Any]:
    """Remove an isolated profile directory after a session ends."""
    if profile_dir is None:
        return {"removed": False, "reason": "no isolated profile"}
    import shutil

    path = Path(profile_dir)
    if not path.exists():
        return {"removed": False, "reason": "already gone"}
    shutil.rmtree(path, ignore_errors=True)
    return {"removed": not path.exists(), "path": str(path)}


__all__ = [
    "PROFILE_PREFS",
    "build_options",
    "clean_profile_dir",
    "create_driver",
    "selenium_version",
]

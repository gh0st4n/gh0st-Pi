"""Data shapes, validators and input schemas for browser automation.

Every browser operation declares its parameters here with `ParameterSpec`, the
same validation contract the tool registry uses. That keeps one validation
style across the platform.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlparse

from core.exceptions import ValidationError
from integrations.base import ParameterSpec

ALLOWED_SCHEMES: Tuple[str, ...] = ("http", "https")
ALLOWED_BY: Tuple[str, ...] = ("css", "xpath", "id", "name", "tag", "link_text", "partial_link_text")
SELECTOR_MAX = 512
URL_MAX = 2048
TEXT_PREVIEW = 200
COOKIE_VALUE_PREVIEW = 6

# Scripts are restricted: no dynamic code evaluation, no credential writes and
# no covert network channels. Each entry is (pattern, human label).
SCRIPT_DENY: Tuple[Tuple[str, str], ...] = (
    (r"\beval\s*\(", "eval()"),
    (r"\bnew\s+Function\b", "the Function constructor"),
    (r"(?<![\w.])Function\s*\(", "the Function constructor"),
    (r"\bimport\s*\(", "dynamic import()"),
    (r"(?<![\w.])require\s*\(", "require()"),
    (r"document\s*\.\s*cookie\s*=", "cookie writes"),
    (r"document\s*\.\s*domain\s*=", "document.domain writes"),
    (r"\bWebSocket\s*\(", "WebSocket connections"),
    (r"navigator\s*\.\s*sendBeacon", "sendBeacon"),
    (r"\bindexedDB\b", "indexedDB access"),
    (r"\b(?:local|session)Storage\s*\.\s*(?:setItem|clear|removeItem)", "storage writes"),
    (r"\bXMLHttpRequest\b", "XMLHttpRequest"),
    (r"(?<![\w.])fetch\s*\(", "fetch()"),
)
_DENY_COMPILED = tuple((re.compile(pattern), label) for pattern, label in SCRIPT_DENY)


def _has_control(text: str) -> bool:
    return "\x00" in text or "\r" in text


def validate_url(value: Any, *, schemes: Sequence[str] = ALLOWED_SCHEMES,
                 max_length: int = URL_MAX, allow_blank: bool = False) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationError("A URL is required")
    if allow_blank and text == "about:blank":
        return text
    if _has_control(text) or "\n" in text:
        raise ValidationError("URL contains forbidden control characters")
    if len(text) > max_length:
        raise ValidationError(f"URL exceeds {max_length} characters")
    parsed = urlparse(text)
    scheme = (parsed.scheme or "").lower()
    if scheme not in schemes:
        raise ValidationError(
            f"Only {', '.join(schemes)} URLs are allowed; blocked scheme '{scheme or 'none'}'",
            details={"url": text, "allowed_schemes": list(schemes)},
        )
    if not parsed.hostname:
        raise ValidationError(f"URL has no host: {text}")
    return text


def validate_selector(value: Any, by: Any = "css") -> Tuple[str, str]:
    strategy = str(by or "css").strip().lower()
    if strategy not in ALLOWED_BY:
        raise ValidationError(
            f"Unknown selector strategy '{strategy}'",
            details={"allowed": list(ALLOWED_BY)},
        )
    selector = str(value or "").strip()
    if not selector:
        raise ValidationError("A selector is required")
    if len(selector) > SELECTOR_MAX:
        raise ValidationError(f"Selector exceeds {SELECTOR_MAX} characters")
    if _has_control(selector) or "\n" in selector:
        raise ValidationError("Selector contains forbidden control characters")
    return selector, strategy


def validate_script(value: Any, max_length: int = 4000) -> str:
    script = str(value or "").strip()
    if not script:
        raise ValidationError("A script is required")
    if len(script) > max_length:
        raise ValidationError(f"Script exceeds {max_length} characters")
    if "\x00" in script:
        raise ValidationError("Script contains a null byte")
    for pattern, label in _DENY_COMPILED:
        if pattern.search(script):
            raise ValidationError(
                f"Script uses {label}, which browser_execute_script does not allow",
                details={"blocked": label},
            )
    return script


def wrap_script(script: str) -> str:
    """Run the fragment as a function body so a `return` value comes back."""
    return f"return (function() {{\n{script}\n}})();"


def truncate(text: Any, limit: int = TEXT_PREVIEW) -> str:
    value = "" if text is None else str(text)
    return value if len(value) <= limit else value[:limit] + "..."


def redact_value(value: Any, keep: int = COOKIE_VALUE_PREVIEW) -> str:
    """Never put a full token or cookie value into the AI context."""
    text = "" if value is None else str(value)
    if not text:
        return ""
    if len(text) <= keep:
        return "***"
    return f"{text[:keep]}***({len(text)} chars)"


def _safe(attribute_getter, default=None):
    try:
        return attribute_getter()
    except Exception:  # stale element or unsupported attribute
        return default


def element_record(element: Any, *, limit_text: int = TEXT_PREVIEW) -> Dict[str, Any]:
    tag = str(_safe(lambda: element.tag_name, "") or "")
    element_type = str(_safe(lambda: element.get_attribute("type"), "") or "").lower()
    value = _safe(lambda: element.get_attribute("value"), "")
    return {
        "tag": tag,
        "id": _safe(lambda: element.get_attribute("id"), "") or "",
        "name": _safe(lambda: element.get_attribute("name"), "") or "",
        "type": element_type or None,
        "classes": str(_safe(lambda: element.get_attribute("class"), "") or "").split()[:8],
        "text": truncate(_safe(lambda: element.text, ""), limit_text),
        "value": redact_value(value) if element_type in ("password", "hidden", "email") else truncate(value, 80),
        "href": truncate(_safe(lambda: element.get_attribute("href"), "") or "", 300),
        "src": truncate(_safe(lambda: element.get_attribute("src"), "") or "", 300),
        "placeholder": _safe(lambda: element.get_attribute("placeholder"), "") or "",
        "autocomplete": _safe(lambda: element.get_attribute("autocomplete"), "") or "",
        "disabled": bool(_safe(lambda: element.get_attribute("disabled"), False)),
        "displayed": bool(_safe(lambda: element.is_displayed(), False)),
        "enabled": bool(_safe(lambda: element.is_enabled(), False)),
    }


def input_record(element: Any) -> Dict[str, Any]:
    record = element_record(element)
    record["required"] = bool(_safe(lambda: element.get_attribute("required"), False))
    record["maxlength"] = _safe(lambda: element.get_attribute("maxlength"), None)
    record["pattern"] = _safe(lambda: element.get_attribute("pattern"), None)
    return record


def link_record(element: Any) -> Dict[str, Any]:
    return {
        "text": truncate(_safe(lambda: element.text, ""), 120),
        "href": truncate(_safe(lambda: element.get_attribute("href"), "") or "", 400),
        "target": _safe(lambda: element.get_attribute("target"), "") or "",
        "rel": _safe(lambda: element.get_attribute("rel"), "") or "",
        "download": bool(_safe(lambda: element.get_attribute("download"), None)),
    }


def form_record(element: Any) -> Dict[str, Any]:
    fields: List[Dict[str, Any]] = []
    for selector in ("input", "select", "textarea", "button"):
        for field in _safe(lambda: element.find_elements("css selector", selector), []) or []:
            fields.append(input_record(field))
    action = _safe(lambda: element.get_attribute("action"), "") or ""
    method = str(_safe(lambda: element.get_attribute("method"), "") or "get").lower()
    has_password = any(field.get("type") == "password" for field in fields)
    names = {str(field.get("name") or "").lower() for field in fields}
    csrf_like = sorted(
        name for name in names
        if any(marker in name for marker in ("csrf", "xsrf", "token", "_token", "authenticity"))
    )
    return {
        "id": _safe(lambda: element.get_attribute("id"), "") or "",
        "name": _safe(lambda: element.get_attribute("name"), "") or "",
        "action": truncate(action, 400),
        "method": method or "get",
        "fields": fields[:60],
        "field_count": len(fields),
        "has_password_field": has_password,
        "autocomplete": _safe(lambda: element.get_attribute("autocomplete"), "") or "",
        "csrf_token_fields": csrf_like,
        "submits_without_token": bool(fields) and not csrf_like,
    }


def meta_record(element: Any) -> Dict[str, Any]:
    return {
        "name": (_safe(lambda: element.get_attribute("name"), "") or
                 _safe(lambda: element.get_attribute("property"), "") or
                 _safe(lambda: element.get_attribute("http-equiv"), "") or ""),
        "content": truncate(_safe(lambda: element.get_attribute("content"), "") or "", 300),
    }


def cookie_record(cookie: Mapping[str, Any], *, include_value: bool = False) -> Dict[str, Any]:
    raw_value = cookie.get("value")
    return {
        "name": cookie.get("name"),
        "domain": cookie.get("domain"),
        "path": cookie.get("path"),
        "secure": bool(cookie.get("secure")),
        "http_only": bool(cookie.get("httpOnly")),
        "same_site": cookie.get("sameSite"),
        "expiry": cookie.get("expiry"),
        "session_cookie": cookie.get("expiry") is None,
        "value": raw_value if include_value else redact_value(raw_value),
        "value_included": bool(include_value),
    }


def page_record(driver: Any) -> Dict[str, Any]:
    handles = _safe(lambda: driver.window_handles, []) or []
    source = _safe(lambda: driver.page_source, "") or ""
    viewport = _safe(
        lambda: driver.execute_script(
            "return {width: window.innerWidth, height: window.innerHeight, "
            "dpr: window.devicePixelRatio, state: document.readyState};"
        ),
        {},
    ) or {}
    return {
        "url": _safe(lambda: driver.current_url, ""),
        "title": _safe(lambda: driver.title, ""),
        "ready_state": viewport.get("state"),
        "viewport": {"width": viewport.get("width"), "height": viewport.get("height"),
                     "device_pixel_ratio": viewport.get("dpr")},
        "window_handles": len(handles),
        "html_length": len(source),
        "cookie_count": len(_safe(lambda: driver.get_cookies(), []) or []),
    }


def strategy_for(by: str) -> str:
    """Translate a short selector strategy into a Selenium `By` value."""
    mapping = {
        "css": "css selector",
        "xpath": "xpath",
        "id": "id",
        "name": "name",
        "tag": "tag name",
        "link_text": "link text",
        "partial_link_text": "partial link text",
    }
    return mapping.get(by, "css selector")


@dataclass(frozen=True)
class OperationSpec:
    """Declarative input schema for one browser operation."""

    name: str
    description: str
    params: Tuple[ParameterSpec, ...] = ()
    requires_session: bool = True
    sensitive: bool = False
    returns: str = "object"

    def spec_map(self) -> Dict[str, ParameterSpec]:
        return {spec.name: spec for spec in self.params}

    def metadata(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "requires_session": self.requires_session,
            "sensitive": self.sensitive,
            "returns": self.returns,
            "parameters": [
                {
                    "name": spec.name,
                    "type": spec.type,
                    "required": spec.required,
                    "default": spec.default,
                    "choices": list(spec.choices),
                    "description": spec.description,
                }
                for spec in self.params
            ],
        }


_SESSION = ParameterSpec("session_id", "string", required=True, max_length=64,
                         description="Session returned by browser_start.")
_SELECTOR = ParameterSpec("selector", "string", max_length=SELECTOR_MAX,
                          description="CSS selector, XPath expression or name/id value.")
_BY = ParameterSpec("by", "string", default="css", choices=ALLOWED_BY,
                    description="Selector strategy.")
_LIMIT = ParameterSpec("limit", "int", default=25, minimum=1, maximum=200,
                       description="Maximum number of records to return.")

OPERATION_LIST: Tuple[OperationSpec, ...] = (
    OperationSpec(
        "browser_check",
        "Report Firefox, GeckoDriver and Selenium versions, compatibility and configuration.",
        requires_session=False,
    ),
    OperationSpec(
        "browser_start",
        "Start an isolated Firefox session and return its session id.",
        params=(
            ParameterSpec("headless", "bool", default=None,
                          description="Override the configured headless setting; omit to use config."),
            ParameterSpec("url", "string", max_length=URL_MAX,
                          description="Optional URL to open immediately (must be in scope)."),
        ),
        requires_session=False,
    ),
    OperationSpec("browser_stop", "Close a session and delete its temporary profile.",
                  params=(_SESSION,)),
    OperationSpec(
        "browser_navigate",
        "Open an authorized URL in the session.",
        params=(_SESSION, ParameterSpec("url", "string", required=True, max_length=URL_MAX,
                                        description="Absolute http(s) URL in the authorized scope.")),
    ),
    OperationSpec("browser_get_page_info", "URL, title, ready state, viewport and cookie count.",
                  params=(_SESSION,)),
    OperationSpec(
        "browser_get_dom",
        "HTML source of the page or of one element, truncated to max_chars.",
        params=(_SESSION, _SELECTOR, _BY,
                ParameterSpec("max_chars", "int", default=20000, minimum=200, maximum=200000)),
    ),
    OperationSpec(
        "browser_find_elements",
        "Find elements by CSS selector or XPath and describe them.",
        params=(_SESSION, _SELECTOR, _BY, _LIMIT),
    ),
    OperationSpec(
        "browser_click",
        "Click the first element that matches the selector.",
        params=(_SESSION, _SELECTOR, _BY,
                ParameterSpec("wait", "int", default=10, minimum=0, maximum=120,
                              description="Seconds to wait for the element to be clickable.")),
    ),
    OperationSpec(
        "browser_fill",
        "Type a value into an input, textarea or contenteditable element.",
        params=(_SESSION, _SELECTOR, _BY,
                ParameterSpec("value", "string", max_length=4000),
                ParameterSpec("clear", "bool", default=True,
                              description="Clear the field before typing."),
                ParameterSpec("sensitive", "bool", default=False,
                              description="Mark the value as sensitive so it is not echoed.")),
    ),
    OperationSpec(
        "browser_submit",
        "Submit the form that contains the selector, or submit the form element itself.",
        params=(_SESSION, _SELECTOR, _BY),
        sensitive=True,
        returns="navigation",
    ),
    OperationSpec(
        "browser_scroll",
        "Scroll the page by pixels or to an element.",
        params=(_SESSION, _SELECTOR, _BY,
                ParameterSpec("x", "int", default=0, minimum=0, maximum=100000),
                ParameterSpec("y", "int", default=0, minimum=0, maximum=100000)),
    ),
    OperationSpec(
        "browser_get_links",
        "List same and cross origin links found in the DOM.",
        params=(_SESSION, _LIMIT,
                ParameterSpec("same_origin_only", "bool", default=False)),
    ),
    OperationSpec("browser_get_forms", "Describe forms, their fields and CSRF token fields.",
                  params=(_SESSION, _LIMIT)),
    OperationSpec(
        "browser_get_cookies",
        "Read cookies. Values are redacted unless include_values is true.",
        params=(_SESSION, ParameterSpec("include_values", "bool", default=False)),
    ),
    OperationSpec(
        "browser_get_storage",
        "Read local or session storage keys with truncated values.",
        params=(_SESSION, ParameterSpec("kind", "string", default="both",
                                        choices=("local", "session", "both")),
                _LIMIT),
    ),
    OperationSpec("browser_get_navigation_history", "Navigation history recorded for the session.",
                  params=(_SESSION, _LIMIT)),
    OperationSpec(
        "browser_get_network_events",
        "Observed requests and resource loads, with the collection source recorded.",
        params=(_SESSION, _LIMIT, ParameterSpec("source", "string", default="all",
                                                choices=("all", "bidi", "performance"))),
    ),
    OperationSpec(
        "browser_take_screenshot",
        "Save a PNG screenshot to the artifacts directory and return its path.",
        params=(_SESSION, ParameterSpec("full_page", "bool", default=False)),
    ),
    OperationSpec(
        "browser_execute_script",
        "Run a restricted JavaScript fragment. eval, Function, fetch, XHR and storage writes are blocked.",
        params=(_SESSION, ParameterSpec("script", "string", required=True, max_length=20000)),
        sensitive=True,
    ),
    OperationSpec("browser_close_tab", "Close the current tab or a named window handle.",
                  params=(_SESSION, ParameterSpec("handle", "string", max_length=200))),
    OperationSpec(
        "browser_switch_tab",
        "Switch to a window handle or to a tab index.",
        params=(_SESSION, ParameterSpec("handle", "string", max_length=200),
                ParameterSpec("index", "int", default=-1, minimum=-1, maximum=50)),
    ),
)

OPERATIONS: Dict[str, OperationSpec] = {spec.name: spec for spec in OPERATION_LIST}


def operation_metadata() -> List[Dict[str, Any]]:
    return [spec.metadata() for spec in OPERATION_LIST]


__all__ = [
    "ALLOWED_BY",
    "ALLOWED_SCHEMES",
    "OPERATIONS",
    "OPERATION_LIST",
    "OperationSpec",
    "cookie_record",
    "element_record",
    "form_record",
    "input_record",
    "link_record",
    "meta_record",
    "operation_metadata",
    "page_record",
    "redact_value",
    "strategy_for",
    "truncate",
    "validate_script",
    "validate_selector",
    "validate_url",
    "wrap_script",
]

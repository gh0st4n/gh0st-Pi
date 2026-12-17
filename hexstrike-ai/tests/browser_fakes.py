"""Deterministic fake WebDriver used by the browser automation tests.

The real browser path needs Firefox and GeckoDriver. These fakes let the unit
tests cover session handling, navigation policy, the controller, monitoring and
the tool interface without starting a browser.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from selenium.common.exceptions import NoSuchElementException, TimeoutException


class FakeTimeout(TimeoutException):
    """Stands in for selenium.common.exceptions.TimeoutException."""


class FakeWebDriverError(Exception):
    """Stands in for selenium.common.exceptions.WebDriverException."""


class FakeElement:
    def __init__(self, tag: str = "div", attrs: Optional[Dict[str, Any]] = None,
                 text: str = "", driver: Any = None, children: Optional[list] = None) -> None:
        self.tag_name = tag
        self.attrs: Dict[str, Any] = dict(attrs or {})
        self.text = text
        self.driver = driver
        self.children: List[FakeElement] = list(children or [])
        self.value = self.attrs.get("value", "")
        self.clicked = 0
        self.submitted = 0
        self.cleared = 0
        self.typed: List[str] = []
        self.displayed = bool(self.attrs.get("displayed", True))
        self.enabled = not bool(self.attrs.get("disabled", False))

    # -- reads ------------------------------------------------------------
    def get_attribute(self, name: str) -> Any:
        if name == "outerHTML":
            return f"<{self.tag_name}>{self.text}</{self.tag_name}>"
        if name == "value":
            return self.value
        return self.attrs.get(name)

    def is_displayed(self) -> bool:
        return self.displayed

    def is_enabled(self) -> bool:
        return self.enabled

    # -- interaction ------------------------------------------------------
    def click(self) -> None:
        if not self.displayed or not self.enabled:
            raise FakeWebDriverError("element is not interactable")
        self.clicked += 1
        target = self.attrs.get("navigates_to")
        if target and self.driver is not None:
            self.driver.current_url = target

    def clear(self) -> None:
        self.cleared += 1
        self.value = ""

    def send_keys(self, value: str) -> None:
        if self.attrs.get("readonly"):
            raise FakeWebDriverError("element is read only")
        self.typed.append(value)
        self.value = value
        if value == "\n" and self.attrs.get("navigates_to") and self.driver:
            self.driver.current_url = self.attrs["navigates_to"]

    def submit(self) -> None:
        self.submitted += 1
        target = self.attrs.get("action")
        if target and self.driver is not None:
            self.driver.current_url = target

    def find_elements(self, by: str, value: str) -> List["FakeElement"]:
        if by == "xpath" and value == "./ancestor::form[1]":
            parent = self.attrs.get("form")
            return [parent] if parent is not None else []
        return [child for child in self.children if child.matches(value)]

    def find_element(self, by: str, value: str) -> "FakeElement":
        found = self.find_elements(by, value)
        if not found:
            raise NoSuchElementException(f"no element for {value}")
        return found[0]

    def matches(self, selector: str) -> bool:
        selector = selector.strip()
        if selector.startswith("#"):
            return self.attrs.get("id") == selector[1:]
        if selector.startswith("."):
            return selector[1:] in str(self.attrs.get("class", "")).split()
        if selector.startswith("[") and selector.endswith("]"):
            return False
        if "[" in selector:
            tag, _, rest = selector.partition("[")
            if tag and tag != "*" and tag != self.tag_name:
                return False
            inner = rest.rstrip("]")
            key, _, raw = inner.partition("=")
            expected = raw.strip("'\"")
            if expected == "":
                return self.attrs.get(key) is not None
            return str(self.attrs.get(key)) == expected
        return selector == self.tag_name


class FakeSwitchTo:
    def __init__(self, driver: "FakeDriver") -> None:
        self.driver = driver

    def window(self, handle: str) -> None:
        if handle not in self.driver.window_handles:
            raise FakeWebDriverError(f"no such window: {handle}")
        self.driver.current_window_handle = handle

    def new_window(self, type: str = "tab") -> str:
        handle = f"window-{len(self.driver.window_handles) + 1}"
        self.driver.window_handles.append(handle)
        self.driver.current_window_handle = handle
        return handle

    @property
    def alert(self) -> Any:
        raise FakeWebDriverError("no such alert")


class FakeNetwork:
    """Minimal WebDriver BiDi network stand-in."""

    def __init__(self) -> None:
        self.request_handlers: List[Any] = []
        self.response_handlers: List[Any] = []

    def add_request_handler(self, event: Any = None, callback: Any = None,
                            url_patterns: Any = None) -> None:
        self.request_handlers.append(callback)

    def add_response_handler(self, url_patterns: Any = None, callback: Any = None) -> None:
        self.response_handlers.append(callback)

    def fire_request(self, url: str, method: str = "GET") -> None:
        for handler in self.request_handlers:
            handler({"request": {"url": url, "method": method}})

    def fire_response(self, url: str, status: int = 200) -> None:
        for handler in self.response_handlers:
            handler({"response": {"url": url, "status": status}})


class FakeScript:
    def __init__(self) -> None:
        self.handlers: List[Any] = []

    def add_console_message_handler(self, callback: Any) -> None:
        self.handlers.append(callback)


class FakeDriver:
    """A small WebDriver substitute with scripted behaviour."""

    def __init__(
        self,
        *,
        start_url: str = "http://lab.local/",
        title: str = "Lab Page",
        elements: Optional[Dict[str, List[FakeElement]]] = None,
        resources: Optional[List[Dict[str, Any]]] = None,
        cookies: Optional[List[Dict[str, Any]]] = None,
        storage: Optional[Dict[str, Any]] = None,
        inline_scripts: Optional[List[str]] = None,
        dom_summary: Optional[Dict[str, Any]] = None,
        globals_map: Optional[Dict[str, Any]] = None,
        redirects: Optional[Dict[str, str]] = None,
        fail_get: bool = False,
        timeout_get: bool = False,
        script_result: Any = None,
        bidi: bool = False,
        console: bool = False,
        pages: Optional[Dict[str, str]] = None,
    ) -> None:
        self.current_url = start_url
        self.title = title
        self.page_source = pages.get(start_url, "<html><body>lab</body></html>") if pages else (
            "<html><body>lab</body></html>"
        )
        self.elements = elements or {}
        self.resources = resources or []
        self._cookies = cookies or []
        self._storage = storage or {"local": {"entries": [], "count": 0},
                                    "session": {"entries": [], "count": 0}}
        self.inline_scripts = inline_scripts or []
        self.dom_summary = dom_summary or self._default_summary()
        self.globals_map = globals_map or {}
        self.redirects = redirects or {}
        self.fail_get = fail_get
        self.timeout_get = timeout_get
        self.script_result = script_result
        self.enable_bidi = bidi
        self.enable_console = console
        self.window_handles = ["window-1"]
        self.current_window_handle = "window-1"
        self.switch_to = FakeSwitchTo(self)
        self.quit_called = False
        self.closed = False
        self.script_calls: List[str] = []
        self.timeouts: Dict[str, Any] = {}
        self.implicit = 0
        self.capabilities = {"browserName": "firefox", "browserVersion": "128.0"}
        if bidi:
            self.network = FakeNetwork()
        if console:
            self.script = FakeScript()

    @staticmethod
    def _default_summary() -> Dict[str, Any]:
        return {
            "elements": 10, "scripts_total": 2, "scripts_external": 1, "scripts_inline": 1,
            "stylesheets": 1, "style_blocks": 0, "forms": 1, "inputs": 2,
            "password_inputs": 1, "buttons": 1, "links": 2, "images": 0, "iframes": 0,
            "meta_tags": 2, "inline_event_handlers": 0, "has_forms": True,
            "comment_nodes": 0,
        }

    # -- driver API -------------------------------------------------------
    def get(self, url: str) -> None:
        if self.fail_get:
            raise FakeWebDriverError("connection refused")
        if self.timeout_get:
            raise FakeTimeout("page load timeout")
        if url in self.redirects:
            self.current_url = self.redirects[url]
            return
        self.current_url = url
        if url == "about:blank":
            self.title = ""
            self.page_source = "<html></html>"

    def find_elements(self, by: str, value: str) -> List[FakeElement]:
        return list(self.elements.get(value, []))

    def find_element(self, by: str, value: str) -> FakeElement:
        found = self.find_elements(by, value)
        if not found:
            raise NoSuchElementException(value)
        return found[0]

    def execute_script(self, script: str, *args: Any) -> Any:
        self.script_calls.append(script[:60])
        if "window.innerWidth" in script:
            return {"width": 1280, "height": 900, "dpr": 1, "state": "complete"}
        if "performance.getEntriesByType('resource')" in script:
            return {"resources": self.resources, "navigation": [
                {"url": self.current_url, "redirect_count": 0, "duration_ms": 12}
            ]}
        if "document.getElementsByTagName" in script:
            return dict(self.dom_summary)
        if "script:not([src])" in script:
            return list(self.inline_scripts)
        if "window.React" in script:
            return dict(self.globals_map)
        if "window.localStorage" in script:
            return dict(self._storage)
        if "el.value = arguments[1]" in script:
            return True
        if "scrollIntoView" in script:
            return True
        if "window.scrollBy" in script:
            return True
        if "window.scrollX" in script:
            return {"x": 0, "y": 120}
        if "const marker = arguments[0]" in script:
            return {"in_text": False, "in_html": False, "in_script": False}
        return self.script_result

    def get_cookies(self) -> List[Dict[str, Any]]:
        return list(self._cookies)

    def save_screenshot(self, path: str) -> bool:
        Path(path).write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return True

    def save_full_page_screenshot(self, path: str) -> bool:
        return self.save_screenshot(path)

    def back(self) -> None:
        self.current_url = "http://lab.local/previous"

    def forward(self) -> None:
        self.current_url = "http://lab.local/forward"

    def implicitly_wait(self, seconds: float) -> None:
        self.implicit = seconds
        self.timeouts["implicit"] = seconds

    def set_page_load_timeout(self, seconds: float) -> None:
        self.timeouts["page_load"] = seconds

    def set_script_timeout(self, seconds: float) -> None:
        self.timeouts["script"] = seconds

    def close(self) -> None:
        if len(self.window_handles) > 1:
            self.window_handles.remove(self.current_window_handle)
            self.current_window_handle = self.window_handles[0]
        else:
            self.closed = True

    def quit(self) -> None:
        self.quit_called = True


def lab_elements() -> Dict[str, List[FakeElement]]:
    """Elements for a small local test application."""
    login_form = FakeElement("form", {"id": "login", "action": "http://lab.local/session",
                                      "method": "post"}, text="login")
    username = FakeElement("input", {"name": "user", "type": "text"}, driver=None)
    password = FakeElement("input", {"name": "pass", "type": "password"}, driver=None)
    submit = FakeElement("button", {"type": "submit", "id": "submit"}, text="Sign in")
    login_form.children = [username, password, submit]
    submit.attrs["form"] = login_form
    password.attrs["form"] = login_form
    elements = {
        "form": [login_form],
        "input, textarea, select": [username, password],
        "input[name='user']": [username],
        "input[name='pass']": [password],
        "a[href]": [
            FakeElement("a", {"href": "http://lab.local/profile", "navigates_to":
                              "http://lab.local/profile"}, text="Profile"),
            FakeElement("a", {"href": "https://outside.example/login?next=/home"},
                        text="Outside"),
            FakeElement("a", {"href": "http://lab.local/admin"}, text="Admin"),
        ],
        "meta": [FakeElement("meta", {"name": "generator", "content": "LabCMS 1.2"})],
        "meta[name='generator']": [FakeElement("meta", {"name": "generator",
                                                        "content": "LabCMS 1.2"})],
        "script[src]": [FakeElement("script", {"src": "http://lab.local/app.js"})],
        "link[rel='stylesheet']": [FakeElement("link",
                                               {"href": "http://lab.local/app.css"})],
        "#submit": [submit],
    }
    for group in elements.values():
        for element in group:
            element.driver = None
    return elements

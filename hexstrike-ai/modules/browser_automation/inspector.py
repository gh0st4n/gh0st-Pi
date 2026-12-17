"""DOM, resource and technology inspection for one browser session."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import requests

from modules.browser_automation.schemas import (
    form_record,
    input_record,
    link_record,
    meta_record,
    truncate,
    validate_selector,
)

DEFAULT_UA = "HexStrike-BrowserAgent/7.0 (authorized assessment)"
MAX_SOURCE = 400_000

DOM_SUMMARY_SCRIPT = """
const count = (selector) => document.querySelectorAll(selector).length;
const inlineHandlers = Array.from(document.querySelectorAll('*')).filter((el) =>
  Array.from(el.attributes || []).some((a) => a.name.startsWith('on'))
).length;
return {
  elements: document.getElementsByTagName('*').length,
  scripts_total: count('script'),
  scripts_external: count('script[src]'),
  scripts_inline: count('script:not([src])'),
  stylesheets: count('link[rel="stylesheet"]'),
  style_blocks: count('style'),
  forms: count('form'),
  inputs: count('input'),
  password_inputs: count('input[type="password"]'),
  buttons: count('button, input[type="submit"]'),
  links: count('a[href]'),
  images: count('img'),
  iframes: count('iframe'),
  meta_tags: count('meta'),
  inline_event_handlers: inlineHandlers,
  has_forms: count('form') > 0,
  comment_nodes: (document.documentElement.outerHTML.match(/<!--/g) || []).length
};
"""

INLINE_SCRIPT_SCRIPT = """
return Array.from(document.querySelectorAll('script:not([src])'))
  .slice(0, 40)
  .map((s) => (s.textContent || '').slice(0, 3000));
"""

GLOBALS_SCRIPT = """
return {
  react: !!window.React || !!document.querySelector('[data-reactroot], #root[data-reactroot]'),
  vue: !!window.Vue || !!document.querySelector('[data-v-app], #app[data-v-app]'),
  angular: !!window.angular || !!document.querySelector('[ng-app], [ng-version]'),
  jquery: !!window.jQuery,
  next: !!window.__NEXT_DATA__,
  nuxt: !!window.__NUXT__,
  shopify: !!window.Shopify,
  wordpress: !!window.wp || !!document.querySelector('link[href*="wp-content"]'),
  drupal: !!window.Drupal,
  svelte: !!document.querySelector('[class*="svelte-"]'),
  bootstrap: !!window.bootstrap,
  recaptcha: !!window.grecaptcha,
  service_worker: !!navigator.serviceWorker,
  web3: !!window.ethereum
};
"""

FRAMEWORK_HINTS = (
    ("react", "React"),
    ("vue", "Vue.js"),
    ("angular", "Angular"),
    ("jquery", "jQuery"),
    ("next", "Next.js"),
    ("nuxt", "Nuxt"),
    ("shopify", "Shopify"),
    ("wordpress", "WordPress"),
    ("drupal", "Drupal"),
    ("svelte", "Svelte"),
    ("bootstrap", "Bootstrap"),
    ("recaptcha", "reCAPTCHA"),
)


class BrowserInspector:
    """Read-only analysis of the loaded document and its surroundings."""

    def __init__(self, session: Any) -> None:
        self.session = session

    @property
    def driver(self) -> Any:
        return self.session.driver

    def _script(self, script: str, *args: Any) -> Any:
        return self.driver.execute_script(script, *args)

    # -- document ---------------------------------------------------------
    def html(self, selector: str = "", by: str = "css", max_chars: int = 20000) -> Dict[str, Any]:
        return self.session.controller.dom(selector, by, max_chars)

    def dom_summary(self) -> Dict[str, Any]:
        try:
            summary = self._script(DOM_SUMMARY_SCRIPT) or {}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        summary["url"] = self.driver.current_url
        summary["title"] = self.driver.title
        return summary

    def inline_scripts(self) -> List[str]:
        try:
            return [str(item) for item in (self._script(INLINE_SCRIPT_SCRIPT) or [])]
        except Exception:
            return []

    def links(self, limit: int = 200, same_origin_only: bool = False) -> Dict[str, Any]:
        elements = self.driver.find_elements("css selector", "a[href]") or []
        origin = urlparse(self.driver.current_url).netloc.lower()
        records: List[Dict[str, Any]] = []
        external = 0
        for element in elements[: max(1, min(int(limit), 1000))]:
            record = link_record(element)
            host = urlparse(record["href"]).netloc.lower()
            record["external"] = bool(host) and host != origin
            if record["external"]:
                external += 1
                if same_origin_only:
                    continue
            records.append(record)
        return {
            "count": len(elements),
            "returned": len(records),
            "external_count": external,
            "base_url": self.driver.current_url,
            "links": records,
        }

    def forms(self, limit: int = 25) -> Dict[str, Any]:
        elements = self.driver.find_elements("css selector", "form") or []
        records = [form_record(element) for element in elements[: max(1, min(int(limit), 100))]]
        return {"count": len(elements), "returned": len(records), "forms": records}

    def inputs(self, limit: int = 100) -> Dict[str, Any]:
        elements = self.driver.find_elements(
            "css selector", "input, textarea, select"
        ) or []
        records = [input_record(element) for element in elements[: max(1, min(int(limit), 300))]]
        password_fields = [record for record in records if record.get("type") == "password"]
        return {
            "count": len(elements),
            "returned": len(records),
            "password_fields": len(password_fields),
            "inputs": records,
        }

    def meta_tags(self, limit: int = 50) -> Dict[str, Any]:
        elements = self.driver.find_elements("css selector", "meta") or []
        records = [meta_record(element) for element in elements[: max(1, min(int(limit), 200))]]
        return {"count": len(elements), "meta": records}

    def scripts(self) -> Dict[str, Any]:
        external = [
            element.get_attribute("src")
            for element in (self.driver.find_elements("css selector", "script[src]") or [])
            if element.get_attribute("src")
        ]
        inline = self.inline_scripts()
        return {
            "external_count": len(external),
            "external": [truncate(url, 400) for url in external[:100]],
            "inline_count": len(inline),
            "inline_previews": [truncate(text, 300) for text in inline[:20]],
        }

    def stylesheets(self) -> Dict[str, Any]:
        elements = self.driver.find_elements("css selector", "link[rel='stylesheet']") or []
        hrefs = [element.get_attribute("href") for element in elements if element.get_attribute("href")]
        return {"count": len(hrefs), "stylesheets": [truncate(url, 400) for url in hrefs[:100]]}

    # -- HTTP view of the same page ---------------------------------------
    def http_response(self, url: str = "", timeout: int = 15) -> Dict[str, Any]:
        """Response headers for the current URL. Used for header analysis only."""
        target = url or self.driver.current_url
        try:
            response = requests.get(
                target,
                timeout=max(1, min(int(timeout), 30)),
                headers={"User-Agent": DEFAULT_UA},
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            return {"url": target, "error": f"{type(exc).__name__}: {exc}"}
        return {
            "url": target,
            "status_code": response.status_code,
            "headers": {key: value for key, value in response.headers.items()},
            "set_cookie": response.raw.headers.getlist("Set-Cookie")
            if hasattr(response.raw, "headers") else [],
            "redirect_chain": [
                {"status": item.status_code, "location": item.headers.get("Location")}
                for item in response.history
            ],
            "redirect_location": response.headers.get("Location"),
        }

    def robots(self, timeout: int = 10) -> Dict[str, Any]:
        return self._text_resource("/robots.txt", timeout)

    def sitemap(self, timeout: int = 10) -> Dict[str, Any]:
        return self._text_resource("/sitemap.xml", timeout)

    def _text_resource(self, path: str, timeout: int) -> Dict[str, Any]:
        base = self.driver.current_url
        parsed = urlparse(base)
        url = urljoin(f"{parsed.scheme}://{parsed.netloc}", path)
        try:
            response = requests.get(
                url, timeout=max(1, min(int(timeout), 30)),
                headers={"User-Agent": DEFAULT_UA}, allow_redirects=False,
            )
        except requests.RequestException as exc:
            return {"url": url, "error": f"{type(exc).__name__}: {exc}"}
        body = response.text[:MAX_SOURCE]
        result: Dict[str, Any] = {
            "url": url,
            "status_code": response.status_code,
            "content_type": response.headers.get("Content-Type"),
            "length": len(body),
            "source": "http-probe",
        }
        if path == "/robots.txt":
            result["disallow"] = [
                line.split(":", 1)[1].strip()
                for line in body.splitlines()[:500] if line.lower().startswith("disallow:")
            ][:100]
            result["sitemaps"] = [
                line.split(":", 1)[1].strip()
                for line in body.splitlines()[:500] if line.lower().startswith("sitemap:")
            ][:20]
        else:
            result["urls"] = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", body)[:100]
        return result

    # -- technology -------------------------------------------------------
    def technologies(self) -> Dict[str, Any]:
        summary = self.dom_summary()
        globals_found: Dict[str, Any] = {}
        try:
            globals_found = self._script(GLOBALS_SCRIPT) or {}
        except Exception:
            globals_found = {}
        detected = [
            label for key, label in FRAMEWORK_HINTS if globals_found.get(key)
        ]
        generator = ""
        for element in self.driver.find_elements("css selector", "meta[name='generator']") or []:
            generator = element.get_attribute("content") or ""
            break
        scripts = self.scripts()
        keywords = set()
        for url in scripts["external"]:
            lowered = url.lower()
            for token in ("react", "vue", "angular", "jquery", "next", "shopify", "wp-",
                          "drupal", "bootstrap", "gtag", "analytics", "svelte"):
                if token in lowered:
                    keywords.add(token)
        headers = self.http_response()
        server = (headers.get("headers") or {}).get("Server", "")
        powered_by = (headers.get("headers") or {}).get("X-Powered-By", "")
        return {
            "generator_meta": generator or None,
            "framework_signals": detected,
            "script_keywords": sorted(keywords),
            "server": server or None,
            "powered_by": powered_by or None,
            "dom": {
                "forms": summary.get("forms"),
                "scripts_external": summary.get("scripts_external"),
                "iframes": summary.get("iframes"),
            },
            "client_globals": {key: bool(value) for key, value in globals_found.items()},
            "http_status": headers.get("status_code"),
        }

    def validate_selector(self, selector: str, by: str) -> Any:
        return validate_selector(selector, by)


__all__ = ["BrowserInspector"]

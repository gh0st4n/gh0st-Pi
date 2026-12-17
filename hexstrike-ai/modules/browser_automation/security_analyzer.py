"""Client-side security analysis on top of a live Firefox session.

Every method returns observed data plus findings that cite that data. A pattern
match alone never becomes a vulnerability: such findings are labelled as
indicators, carry low confidence and stay `unverified`.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, urlparse, urlunparse

import requests

from core.context import Evidence, Finding, Severity
from modules.browser_automation.schemas import redact_value, truncate
from modules.web_security.module import header_findings

MODULE = "browser_automation"
DEFAULT_UA = "HexStrike-BrowserAgent/7.0 (authorized assessment)"
PROBE_ORIGIN = "https://hexstrike-probe.invalid"
REDIRECT_PARAMS = ("url", "next", "redirect", "redirect_uri", "return", "returnurl",
                   "return_url", "dest", "destination", "continue", "target", "r", "u")
SINK_PATTERNS = (
    (r"\binnerHTML\s*=", "innerHTML assignment"),
    (r"\bouterHTML\s*=", "outerHTML assignment"),
    (r"insertAdjacentHTML\s*\(", "insertAdjacentHTML()"),
    (r"document\s*\.\s*write\s*\(", "document.write()"),
    (r"\beval\s*\(", "eval()"),
    (r"new\s+Function\s*\(", "Function constructor"),
    (r"location\s*\.\s*(?:hash|search|href)", "location value read"),
    (r"\bdangerouslySetInnerHTML\b", "React dangerouslySetInnerHTML"),
    (r"\.html\s*\(\s*[^)]", "jQuery .html()"),
)
SECRET_PATTERNS = (
    (r"AKIA[0-9A-Z]{16}", "AWS access key id"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key block"),
    (r"(?:api[_-]?key|apikey|secret|token)\s*[:=]\s*['\"][^'\"]{8,}", "inline key or token"),
    (r"Bearer\s+[A-Za-z0-9\-._~+/]{20,}", "bearer token"),
)
PRIVILEGED_PATHS = ("/admin", "/dashboard", "/settings", "/internal", "/manage", "/api/admin")


class BrowserSecurityAnalyzer:
    """Authentication, session, DOM and header analysis for one session."""

    def __init__(self, session: Any) -> None:
        self.session = session

    @property
    def driver(self) -> Any:
        return self.session.driver

    @property
    def inspector(self) -> Any:
        return self.session.inspector

    def _url(self) -> str:
        try:
            return self.driver.current_url
        except Exception:
            return ""

    def _finding(self, *, title: str, severity: Severity, description: str, kind: str,
                 data: Dict[str, Any], cwe: tuple = (), remediation: str = "",
                 confidence: float = 0.6, target: str = "") -> Finding:
        url = target or self._url()
        return Finding(
            title=title,
            severity=severity,
            module=MODULE,
            target=url,
            description=description,
            confidence=confidence,
            evidence=[Evidence(kind, title, data, "firefox")],
            cwe=cwe,
            remediation=remediation,
            metadata={"location": url},
        )

    # -- HTTP security headers -------------------------------------------
    def security_headers(self) -> Dict[str, Any]:
        response = self.inspector.http_response()
        if response.get("error"):
            return {"data": response, "findings": []}
        findings = header_findings(response["url"], dict(response.get("headers") or {}), MODULE)
        for finding in findings:
            for evidence in finding.evidence:
                evidence.source = "browser-http-probe"
        return {
            "data": {
                "url": response["url"],
                "status_code": response.get("status_code"),
                "headers": dict(response.get("headers") or {}),
                "finding_count": len(findings),
            },
            "findings": findings,
        }

    # -- cookies and session ---------------------------------------------
    def cookie_security(self, *, include_values: bool = False) -> Dict[str, Any]:
        cookies = self.session.cookies(include_values=include_values)["cookies"]
        url = self._url()
        findings: List[Finding] = []
        https = urlparse(url).scheme == "https"
        for cookie in cookies:
            name = cookie.get("name") or "cookie"
            problems = []
            if https and not cookie["secure"]:
                problems.append("missing Secure flag")
            if not cookie["http_only"]:
                problems.append("missing HttpOnly flag")
            same_site = (cookie.get("same_site") or "").lower()
            if not same_site:
                problems.append("missing SameSite attribute")
            elif same_site == "none" and not cookie["secure"]:
                problems.append("SameSite=None without Secure")
            if not problems:
                continue
            findings.append(self._finding(
                title=f"Cookie '{name}' has weak attributes",
                severity=Severity.LOW,
                description=(
                    "Observed cookie flags: " + ", ".join(problems)
                    + ". This affects how script and cross-site requests can reach the cookie."
                ),
                kind="browser_cookie",
                data={"cookie": name, "domain": cookie.get("domain"), "path": cookie.get("path"),
                      "secure": cookie["secure"], "http_only": cookie["http_only"],
                      "same_site": cookie.get("same_site"), "problems": problems},
                cwe=("CWE-1004", "CWE-614"),
                remediation="Set Secure, HttpOnly and SameSite=Lax (or Strict) on session cookies.",
                confidence=0.85,
                target=url,
            ))
        return {
            "data": {"count": len(cookies), "cookies": cookies,
                     "values_redacted": not include_values},
            "findings": findings,
        }

    def session_management(self) -> Dict[str, Any]:
        cookies = self.session.cookies()["cookies"]
        long_lived = []
        session_only = []
        for cookie in cookies:
            expiry = cookie.get("expiry")
            if expiry is None:
                session_only.append(cookie.get("name"))
            else:
                try:
                    if int(expiry) > 31_536_000:
                        long_lived.append({"cookie": cookie.get("name"), "expiry": expiry})
                except (TypeError, ValueError):
                    continue
        logout_links = [
            link["href"] for link in self.session.inspector.links(limit=300)["links"]
            if any(token in (link["href"] or "").lower()
                   for token in ("logout", "signout", "sign-out", "log-out"))
        ][:10]
        findings: List[Finding] = []
        if long_lived:
            findings.append(self._finding(
                title="Session cookie lifetime exceeds one year",
                severity=Severity.LOW,
                description=(
                    "Observed cookie expiry values beyond one year. Long lived session "
                    "identifiers widen the window for replay after theft."
                ),
                kind="browser_cookie",
                data={"cookies": long_lived},
                cwe=("CWE-613",),
                remediation="Keep session cookie lifetime short and rotate identifiers.",
                confidence=0.7,
            ))
        return {
            "data": {
                "cookies_total": len(cookies),
                "session_cookies": session_only,
                "long_lived": long_lived,
                "logout_link_candidates": logout_links,
                "expiration_test": "not executed: it needs two authenticated sessions",
                "logout_test": "not executed: it changes server state and needs approval",
            },
            "findings": findings,
        }

    # -- authentication and forms ----------------------------------------
    def authentication_flow(self) -> Dict[str, Any]:
        forms = self.session.inspector.forms(limit=25)["forms"]
        login_forms = [
            form for form in forms
            if form["has_password_field"] or any(
                token in (form.get("action") or "").lower()
                for token in ("login", "signin", "sign-in", "auth", "session", "token", "oauth")
            )
        ]
        auth_endpoints = set()
        base = self._url()
        for form in login_forms:
            if form.get("action"):
                auth_endpoints.add(form["action"])
        for link in self.session.inspector.links(limit=300)["links"]:
            href = (link.get("href") or "").lower()
            if any(token in href for token in ("oauth", "openid", "sso", "login", "saml")):
                auth_endpoints.add(link["href"])
        observations = []
        for form in login_forms:
            observations.append({
                "action": form["action"],
                "method": form["method"],
                "password_field": form["has_password_field"],
                "csrf_token_fields": form["csrf_token_fields"],
                "autocomplete": form["autocomplete"] or None,
            })
        findings: List[Finding] = []
        for form in login_forms:
            action = form.get("action") or ""
            method = (form.get("method") or "get").lower()
            if action.lower().startswith("http://"):
                findings.append(self._finding(
                    title="Authentication form submits over plain HTTP",
                    severity=Severity.MEDIUM,
                    description=(
                        "The login form action uses http://, so the credentials and the "
                        "session cookie can be read or modified on the network."
                    ),
                    kind="browser_form",
                    data={"action": action, "method": method},
                    cwe=("CWE-319",),
                    remediation="Serve the login form and its action over HTTPS only.",
                    confidence=0.9,
                ))
            if method == "get" and form["has_password_field"]:
                findings.append(self._finding(
                    title="Password submitted with the GET method",
                    severity=Severity.MEDIUM,
                    description=(
                        "A password field is inside a form that uses GET, which places the "
                        "value in the URL, browser history and server logs."
                    ),
                    kind="browser_form",
                    data={"action": action, "method": method},
                    cwe=("CWE-598",),
                    remediation="Submit credentials with POST over HTTPS.",
                    confidence=0.85,
                ))
        return {
            "data": {
                "forms_total": len(forms),
                "login_forms": observations,
                "auth_endpoints": sorted(auth_endpoints)[:20],
                "session_cookie_names": [
                    cookie.get("name") for cookie in self.session.cookies()["cookies"]
                ],
                "note": "Login flows were inspected, not exercised. No credentials were sent.",
            },
            "findings": findings,
        }

    def form_security(self) -> Dict[str, Any]:
        forms = self.session.inspector.forms(limit=25)["forms"]
        url = self._url()
        current_host = urlparse(url).netloc.lower()
        findings: List[Finding] = []
        state_changing = []
        for form in forms:
            method = (form.get("method") or "get").lower()
            action = form.get("action") or ""
            host = urlparse(action).netloc.lower() if action else ""
            record = {
                "action": action or "(same page)",
                "method": method,
                "fields": form.get("field_count"),
                "csrf_token_fields": form.get("csrf_token_fields"),
                "cross_origin_action": bool(host) and host != current_host,
            }
            if method == "post":
                state_changing.append(record)
                if not form["csrf_token_fields"]:
                    findings.append(self._finding(
                        title="POST form without an anti-CSRF token field",
                        severity=Severity.LOW,
                        description=(
                            "A POST form has no hidden CSRF-like field. SameSite cookies or an "
                            "Origin check can still protect it, so this is an indicator only."
                        ),
                        kind="browser_form",
                        data=record,
                        cwe=("CWE-352",),
                        remediation="Send and verify a per-session anti-CSRF token.",
                        confidence=0.35,
                    ))
            if record["cross_origin_action"]:
                findings.append(self._finding(
                    title="Form posts to a different origin",
                    severity=Severity.LOW,
                    description=(
                        "The form action points to another host. Confirm the destination is "
                        "intended and in scope."
                    ),
                    kind="browser_form",
                    data=record,
                    cwe=("CWE-20",),
                    remediation="Keep form actions on the same origin, or document the exception.",
                    confidence=0.4,
                ))
        return {
            "data": {"forms_total": len(forms), "state_changing_forms": state_changing},
            "findings": findings,
        }

    # -- client side ------------------------------------------------------
    def client_side_analysis(self) -> Dict[str, Any]:
        inline = self.session.inspector.inline_scripts()
        joined = "\n".join(inline)
        sink_hits = sorted(
            {label for pattern, label in SINK_PATTERNS if re.search(pattern, joined)}
        )
        secret_hits = []
        for pattern, label in SECRET_PATTERNS:
            for match in re.findall(pattern, joined)[:3]:
                secret_hits.append({"kind": label, "sample": redact_value(match)})
        headers = self.session.inspector.http_response()
        csp = ""
        for key, value in (headers.get("headers") or {}).items():
            if key.lower() == "content-security-policy":
                csp = value
        weak_csp = [token for token in ("unsafe-inline", "unsafe-eval", "*")
                    if token in csp]
        summary = self.session.inspector.dom_summary()
        findings: List[Finding] = []
        if sink_hits:
            findings.append(self._finding(
                title="Client-side DOM sink pattern observed",
                severity=Severity.INFO,
                description=(
                    "Inline script contains DOM sink patterns: " + ", ".join(sink_hits)
                    + ". This is an indicator; a working DOM XSS needs a source to sink path "
                    "that the tester must reproduce."
                ),
                kind="browser_dom",
                data={"patterns": sink_hits, "inline_scripts": len(inline),
                      "inline_event_handlers": summary.get("inline_event_handlers")},
                cwe=("CWE-79",),
                remediation="Use textContent or a sanitiser, and remove inline handlers.",
                confidence=0.3,
            ))
        if weak_csp:
            findings.append(self._finding(
                title="Content-Security-Policy allows inline or eval script",
                severity=Severity.LOW,
                description=(
                    "The CSP contains: " + ", ".join(weak_csp)
                    + ". These directives weaken the protection that CSP is meant to add."
                ),
                kind="http_header",
                data={"content_security_policy": truncate(csp, 500), "weak_directives": weak_csp},
                cwe=("CWE-693",),
                remediation="Remove unsafe-inline/unsafe-eval and use nonces or hashes.",
                confidence=0.8,
            ))
        if secret_hits:
            findings.append(self._finding(
                title="Possible secret material in inline script",
                severity=Severity.LOW,
                description=(
                    "Inline script matched secret-like patterns. Values are redacted here; "
                    "confirm each hit before reporting."
                ),
                kind="browser_dom",
                data={"matches": secret_hits},
                cwe=("CWE-200",),
                remediation="Move secrets server side and rotate exposed values.",
                confidence=0.35,
            ))
        storage = self.session.storage("both", limit=50)
        keys = {
            kind: [entry.get("key") for entry in section.get("entries", [])]
            for kind, section in (storage.get("storage") or {}).items()
        }
        privileged = []
        for link in self.session.inspector.links(limit=300)["links"]:
            href = (link.get("href") or "").lower()
            if any(path in href for path in PRIVILEGED_PATHS):
                privileged.append(link["href"])
        return {
            "data": {
                "inline_scripts": len(inline),
                "sink_patterns": sink_hits,
                "weak_csp_directives": weak_csp,
                "secret_pattern_matches": secret_hits,
                "storage_keys": keys,
                "privileged_link_candidates": privileged[:20],
                "forms": summary.get("forms"),
                "inline_event_handlers": summary.get("inline_event_handlers"),
            },
            "findings": findings,
        }

    # -- CORS and redirects ----------------------------------------------
    def cors_behavior(self, timeout: int = 15) -> Dict[str, Any]:
        url = self._url()
        try:
            response = requests.get(
                url,
                timeout=max(1, min(int(timeout), 30)),
                headers={"User-Agent": DEFAULT_UA, "Origin": PROBE_ORIGIN},
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            return {"data": {"error": f"{type(exc).__name__}: {exc}"}, "findings": []}
        allow_origin = response.headers.get("Access-Control-Allow-Origin", "")
        allow_credentials = response.headers.get(
            "Access-Control-Allow-Credentials", "false"
        ).lower() == "true"
        reflected = PROBE_ORIGIN in allow_origin
        wildcard = allow_origin.strip() == "*"
        findings: List[Finding] = []
        if reflected or (wildcard and allow_credentials):
            findings.append(self._finding(
                title="Permissive CORS policy",
                severity=Severity.HIGH if allow_credentials else Severity.MEDIUM,
                description=(
                    "The response accepted an arbitrary Origin"
                    + (" and allows credentials." if allow_credentials else ".")
                ),
                kind="http_header",
                data={"origin_sent": PROBE_ORIGIN, "allow_origin": allow_origin,
                      "allow_credentials": allow_credentials},
                cwe=("CWE-942",),
                remediation="Validate the Origin header against an explicit allowlist.",
                confidence=0.95,
                target=url,
            ))
        return {
            "data": {"allow_origin": allow_origin, "allow_credentials": allow_credentials,
                     "reflected": reflected, "wildcard": wildcard},
            "findings": findings,
        }

    def open_redirect_candidates(self) -> Dict[str, Any]:
        """List links whose query parameters look like a redirect target.

        Nothing is followed: the candidate list is evidence for a manual test.
        """
        url = self._url()
        host = urlparse(url).netloc.lower()
        candidates = []
        for link in self.session.inspector.links(limit=400)["links"]:
            href = link.get("href") or ""
            parsed = urlparse(href)
            params = [name for name, _ in parse_qsl(parsed.query, keep_blank_values=True)]
            hit = [name for name in params if name.lower() in REDIRECT_PARAMS]
            if hit:
                candidates.append({"href": href[:400], "parameters": hit,
                                   "same_host": parsed.netloc.lower() == host})
        findings: List[Finding] = []
        if candidates:
            findings.append(self._finding(
                title="Potential open redirect parameters in links",
                severity=Severity.INFO,
                description=(
                    f"{len(candidates)} link(s) carry a redirect-like parameter. The targets "
                    "were not followed; a manual test must confirm any redirect behaviour."
                ),
                kind="browser_dom",
                data={"candidates": candidates[:10]},
                cwe=("CWE-601",),
                remediation="Allow only relative paths or an allowlist of destination hosts.",
                confidence=0.25,
            ))
        return {"data": {"candidates": candidates[:20], "followed": False},
                "findings": findings}

    # -- DOM reflection ---------------------------------------------------
    def dom_reflection(self, marker: str) -> Dict[str, Any]:
        """Navigate with a fragment marker and look for it in the rendered DOM.

        A fragment never reaches the server, so this only tests client-side code.
        """
        current = self._url()
        parsed = urlparse(current)
        probe_url = urlunparse(parsed._replace(fragment=f"hsx{marker}"))
        self.session.navigate(probe_url, label="dom-reflection-probe")
        script = (
            "const marker = arguments[0];"
            "const bodyText = document.body ? document.body.innerText : '';"
            "const html = document.documentElement.outerHTML || '';"
            "return {in_text: bodyText.indexOf(marker) !== -1,"
            "        in_html: html.indexOf(marker) !== -1,"
            "        in_script: Array.from(document.scripts)"
            "            .some((s) => (s.textContent || '').indexOf(marker) !== -1)};"
        )
        try:
            observed = self.driver.execute_script(script, marker) or {}
        except Exception as exc:
            return {"data": {"error": f"{type(exc).__name__}: {str(exc)[:200]}"},
                    "findings": []}
        findings: List[Finding] = []
        if observed.get("in_script") or observed.get("in_text"):
            findings.append(self._finding(
                title="URL fragment reached the DOM",
                severity=Severity.INFO,
                description=(
                    "A unique fragment marker appeared in the rendered DOM"
                    + (" inside a script block" if observed.get("in_script") else " as text")
                    + ". This is a DOM XSS indicator only; confirm whether untrusted input "
                    "reaches a sink."
                ),
                kind="browser_dom",
                data={"probe_url": probe_url, "marker": f"hsx{marker}", **observed},
                cwe=("CWE-79",),
                remediation="Treat the fragment as untrusted and render it as text.",
                confidence=0.3,
                target=current,
            ))
        return {"data": {"probe_url": probe_url, **observed}, "findings": findings}

    # -- aggregate --------------------------------------------------------
    def analyze(self, *, active: bool = False, marker: str = "") -> Dict[str, Any]:
        sections: Dict[str, Any] = {}
        findings: List[Finding] = []
        steps = (
            ("security_headers", self.security_headers),
            ("cookies", self.cookie_security),
            ("session_management", self.session_management),
            ("authentication", self.authentication_flow),
            ("forms", self.form_security),
            ("client_side", self.client_side_analysis),
            ("cors", self.cors_behavior),
            ("open_redirect_candidates", self.open_redirect_candidates),
        )
        for name, method in steps:
            try:
                outcome = method()
            except Exception as exc:  # one failing check must not stop the rest
                sections[name] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
                continue
            sections[name] = outcome.get("data", {})
            findings.extend(outcome.get("findings", []))
        if active and marker:
            try:
                reflection = self.dom_reflection(marker)
                sections["dom_reflection"] = reflection.get("data", {})
                findings.extend(reflection.get("findings", []))
            except Exception as exc:
                sections["dom_reflection"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
        sections["network"] = self.session.monitor.summary()
        return {"data": sections, "findings": findings}


__all__ = ["BrowserSecurityAnalyzer", "MODULE"]

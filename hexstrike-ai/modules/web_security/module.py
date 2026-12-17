"""Web application security checks with evidence based findings."""

from __future__ import annotations

import random
import re
import string
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests

from core import approval as approval_gate
from core.context import AnalysisContext, Evidence, Finding, Severity
from modules.base import ModuleResult, SecurityModule, Timer
from modules.reconnaissance.module import normalize_url

WORDLIST = Path(__file__).resolve().parent / "wordlists" / "common.txt"
DEFAULT_UA = "HexStrike-AI/7.0 (authorized assessment)"
SQL_ERROR_SIGNATURES = (
    "you have an error in your sql syntax",
    "sqlstate",
    "unclosed quotation mark",
    "quoted string not properly terminated",
    "pg_query()",
    "ora-01756",
    "microsoft odbc",
)
MAX_BODY = 200_000


def _has_version(value: str) -> bool:
    return bool(re.search(r"\d+\.\d+", value or ""))


def header_findings(url: str, headers: Dict[str, str], module: str) -> List[Finding]:
    lower = {k.lower(): v for k, v in headers.items()}
    findings: List[Finding] = []

    def add(title: str, severity: Severity, description: str, header: str, remediation: str,
            cwe: str = "CWE-693", confidence: float = 0.9) -> None:
        findings.append(
            Finding(
                title=title,
                severity=severity,
                module=module,
                target=url,
                description=description,
                confidence=confidence,
                evidence=[
                    Evidence("http_header", f"Observed header state for {header}",
                             {"header": header, "present": header.lower() in lower,
                              "value": lower.get(header.lower())}, "http-probe")
                ],
                cwe=(cwe,),
                remediation=remediation,
                metadata={"location": url},
            )
        )

    if "content-security-policy" not in lower:
        add("Missing Content-Security-Policy", Severity.LOW,
            "No CSP header is set, so injected script has no browser enforced restriction.",
            "Content-Security-Policy", "Define a restrictive Content-Security-Policy.", "CWE-693")
    if "strict-transport-security" not in lower:
        add("Missing Strict-Transport-Security", Severity.LOW,
            "HSTS is not enforced, which allows protocol downgrade attacks.",
            "Strict-Transport-Security", "Send HSTS with a long max-age over HTTPS.", "CWE-319")
    if "x-content-type-options" not in lower:
        add("Missing X-Content-Type-Options", Severity.LOW,
            "MIME sniffing is not disabled.",
            "X-Content-Type-Options", "Send X-Content-Type-Options: nosniff.", "CWE-693")
    if "x-frame-options" not in lower and "frame-ancestors" not in lower.get("content-security-policy", ""):
        add("Clickjacking protection is absent", Severity.LOW,
            "Neither X-Frame-Options nor CSP frame-ancestors restricts framing.",
            "X-Frame-Options", "Send X-Frame-Options: DENY or use CSP frame-ancestors.", "CWE-1021")
    if "referrer-policy" not in lower:
        add("Missing Referrer-Policy", Severity.LOW,
            "Referrer leakage is not limited.",
            "Referrer-Policy", "Send Referrer-Policy: strict-origin-when-cross-origin.", "CWE-200")
    return findings


def cookie_findings(url: str, set_cookies: List[str], module: str) -> List[Finding]:
    findings: List[Finding] = []
    for raw in set_cookies:
        name = raw.split("=", 1)[0].strip() or "cookie"
        flags = {part.strip().lower() for part in raw.split(";")[1:]}
        missing = [flag for flag in ("secure", "httponly", "samesite") if not any(f.startswith(flag) for f in flags)]
        if not missing:
            continue
        findings.append(
            Finding(
                title=f"Cookie '{name}' lacks security flags",
                severity=Severity.LOW,
                module=module,
                target=url,
                description=f"Set-Cookie for '{name}' is missing: {', '.join(missing)}.",
                confidence=0.85,
                evidence=[
                    Evidence("http_header", "Set-Cookie attributes",
                             {"cookie": name, "missing": missing,
                              "raw_without_value": re.sub(r"=[^;]*", "=***", raw)[:300]},
                             "http-probe")
                ],
                cwe=("CWE-1004", "CWE-614"),
                remediation="Set Secure, HttpOnly and SameSite on session cookies.",
                metadata={"location": url},
            )
        )
    return findings


class WebSecurityModule(SecurityModule):
    name = "web_security"
    description = "HTTP header, CORS, cookie, path discovery and reflection checks."

    def _get(self, url: str, *, headers: Optional[Dict[str, str]] = None,
             timeout: int = 15, allow_redirects: bool = True) -> requests.Response:
        merged = {"User-Agent": DEFAULT_UA}
        merged.update(headers or {})
        return requests.get(url, headers=merged, timeout=timeout, allow_redirects=allow_redirects)

    def analyze(
        self,
        context: AnalysisContext,
        target: str,
        options: Optional[Dict[str, Any]] = None,
    ) -> ModuleResult:
        options = options or {}
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            self.enforce_scope(context, target)
            url = normalize_url(target, options.get("scheme", "https"))
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https"):
                result.success = False
                result.errors.append("Only http and https URLs are supported")
                result.duration = timer.elapsed
                return self.record(context, result)

            timeout = min(30, int(options.get("timeout", 15)))
            data: Dict[str, Any] = {"url": url, "checks": {}}
            try:
                response = self._get(url, timeout=timeout)
            except requests.RequestException as exc:
                result.success = False
                result.errors.append(f"Request failed: {exc}")
                result.data = data
                result.duration = timer.elapsed
                return self.record(context, result)

            data["status_code"] = response.status_code
            data["checks"]["security_headers"] = {"status": response.status_code}
            result.findings.extend(header_findings(url, dict(response.headers), self.name))
            set_cookies = response.raw.headers.getlist("Set-Cookie") if hasattr(response.raw, "headers") else []
            if set_cookies:
                result.findings.extend(cookie_findings(url, set_cookies, self.name))
                data["checks"]["cookies"] = {"count": len(set_cookies)}

            data["checks"]["cors"] = self._check_cors(url, timeout, result)

            if options.get("active"):
                approval_gate.require(context.settings, context.approval, approval_gate.ACTIVE_TESTING)
                if options.get("ffuf"):
                    data["checks"]["ffuf"] = self._ffuf_discovery(context, url, result)
                data["checks"]["paths"] = self._enumerate_paths(
                    context, url, timeout, result,
                    max_paths=min(50, int(options.get("max_paths", 30))),
                    delay=min(2.0, float(options.get("delay", 0.2))),
                )
                data["checks"]["reflection"] = self._probe_reflection(url, timeout, result)
                data["checks"]["sqli_errors"] = self._probe_sqli(url, timeout, result)
            else:
                data["checks"]["active"] = "skipped: active testing not requested"

            data["manual_checks"] = [
                "Authorization matrix (IDOR) needs two authenticated accounts",
                "Business logic abuse needs a documented workflow",
                "File upload handling needs an authorized upload endpoint",
                "SSTI and command injection need manual payload design",
            ]
            result.data = data
        result.duration = timer.elapsed
        return self.record(context, result)

    def _check_cors(self, url: str, timeout: int, result: ModuleResult) -> Dict[str, Any]:
        origin = "https://hexstrike-probe.invalid"
        try:
            response = self._get(url, headers={"Origin": origin}, timeout=timeout)
        except requests.RequestException as exc:
            result.errors.append(f"CORS check failed: {exc}")
            return {"error": str(exc)}
        allow_origin = response.headers.get("Access-Control-Allow-Origin", "")
        allow_credentials = response.headers.get("Access-Control-Allow-Credentials", "false").lower() == "true"
        reflected = origin in allow_origin
        wildcard = allow_origin.strip() == "*"
        record = {"allow_origin": allow_origin, "allow_credentials": allow_credentials,
                  "reflected": reflected, "wildcard": wildcard}
        if reflected or (wildcard and allow_credentials):
            severity = Severity.HIGH if allow_credentials else Severity.MEDIUM
            result.findings.append(
                Finding(
                    title="Permissive CORS policy",
                    severity=severity,
                    module=self.name,
                    target=url,
                    description=(
                        "The server accepts an arbitrary Origin"
                        + (" and allows credentials." if allow_credentials else ".")
                    ),
                    confidence=0.95,
                    evidence=[Evidence("http_header", "CORS response to a foreign Origin",
                                       {"origin_sent": origin, "allow_origin": allow_origin,
                                        "allow_credentials": allow_credentials}, "http-probe")],
                    cwe=("CWE-942",),
                    remediation="Validate the Origin header against an explicit allowlist.",
                    metadata={"location": url},
                )
            )
        return record

    def _ffuf_discovery(self, context: AnalysisContext, url: str,
                        result: ModuleResult) -> Dict[str, Any]:
        if not WORDLIST.exists():
            result.errors.append("Path wordlist is missing")
            return {"error": "wordlist missing"}
        tool_result = self.run_tool(
            context,
            "ffuf",
            {"target": url.rstrip("/") + "/FUZZ", "wordlist": str(WORDLIST)},
            result,
        )
        if tool_result is None:
            result.errors.append("ffuf is not available; ffuf discovery skipped")
            return {"skipped": True, "error": "ffuf is not available"}
        matches = tool_result.parsed.get("matches", [])
        if matches:
            result.findings.append(
                Finding(
                    title=f"ffuf discovered {len(matches)} reachable path(s)",
                    severity=Severity.INFO,
                    module=self.name,
                    target=url,
                    description=(
                        "ffuf found reachable paths. Review each result manually; a reachable "
                        "path is an observation, not a vulnerability."
                    ),
                    confidence=0.75,
                    evidence=[
                        Evidence(
                            kind="tool_output",
                            description="ffuf silent output matches",
                            data={"matches": matches[:20]},
                            source="ffuf",
                        )
                    ],
                    metadata={"location": url},
                )
            )
        return {
            "wordlist": str(WORDLIST.name),
            "matches": matches[:50],
            "match_count": len(matches),
            "success": tool_result.success,
        }

    def _enumerate_paths(self, context: AnalysisContext, url: str, timeout: int,
                         result: ModuleResult, *, max_paths: int, delay: float) -> Dict[str, Any]:
        if not WORDLIST.exists():
            result.errors.append("Path wordlist is missing")
            return {"error": "wordlist missing"}
        candidates = [line.strip() for line in WORDLIST.read_text(encoding="utf-8").splitlines() if line.strip()]
        base = url.rstrip("/") + "/"
        hits: List[Dict[str, Any]] = []
        for candidate in candidates[:max_paths]:
            probe = base + candidate
            try:
                response = self._get(probe, timeout=timeout, allow_redirects=False)
            except requests.RequestException:
                continue
            if response.status_code in (200, 204, 301, 302, 401, 403):
                hits.append({"path": candidate, "status": response.status_code,
                             "length": len(response.content[:MAX_BODY])})
            time.sleep(delay)
        if hits:
            result.findings.append(
                Finding(
                    title=f"{len(hits)} reachable web paths",
                    severity=Severity.INFO,
                    module=self.name,
                    target=url,
                    description="Directory discovery found reachable paths. Review each for sensitive data.",
                    confidence=0.8,
                    evidence=[Evidence("http_probe", "Path enumeration results",
                                       {"hits": hits[:20]}, "web-enumeration")],
                    metadata={"location": url},
                )
            )
        return {"tested": min(len(candidates), max_paths), "hits": hits}

    def _probe_reflection(self, url: str, timeout: int, result: ModuleResult) -> Dict[str, Any]:
        parsed = urlparse(url)
        params = parse_qsl(parsed.query, keep_blank_values=True)
        if not params:
            return {"skipped": "no query parameters"}
        marker = "hsx" + "".join(random.choices(string.ascii_lowercase, k=8))
        observations: List[Dict[str, Any]] = []
        reflected_params: List[str] = []
        for index, (name, _) in enumerate(params[:10]):
            mutated = list(params)
            mutated[index] = (name, marker)
            probe_url = urlunparse(parsed._replace(query=urlencode(mutated)))
            try:
                response = self._get(probe_url, timeout=timeout)
            except requests.RequestException:
                continue
            if marker in response.text[:MAX_BODY]:
                reflected_params.append(name)
                observations.append({"parameter": name, "marker": marker, "status": response.status_code})
        if reflected_params:
            result.findings.append(
                Finding(
                    title="Reflected input without output encoding",
                    severity=Severity.MEDIUM,
                    module=self.name,
                    target=url,
                    description=(
                        "A unique marker was returned verbatim. This is a reflection signal, "
                        "not proof of cross-site scripting; a browser context test is required."
                    ),
                    confidence=0.45,
                    evidence=[Evidence("http_response", "Marker reflected in the response body",
                                       {"parameters": reflected_params, "observations": observations},
                                       "reflection-probe")],
                    cwe=("CWE-79",),
                    remediation="Encode output for the correct context and add a strict CSP.",
                    metadata={"location": url},
                )
            )
        return {"tested_parameters": min(len(params), 10), "reflected": reflected_params}

    def _probe_sqli(self, url: str, timeout: int, result: ModuleResult) -> Dict[str, Any]:
        parsed = urlparse(url)
        params = parse_qsl(parsed.query, keep_blank_values=True)
        if not params:
            return {"skipped": "no query parameters"}
        errors: List[Dict[str, Any]] = []
        for index, (name, value) in enumerate(params[:10]):
            mutated = list(params)
            mutated[index] = (name, value + "'")
            probe_url = urlunparse(parsed._replace(query=urlencode(mutated)))
            try:
                response = self._get(probe_url, timeout=timeout)
            except requests.RequestException:
                continue
            body = response.text[:MAX_BODY].lower()
            signature = next((sig for sig in SQL_ERROR_SIGNATURES if sig in body), None)
            if signature:
                errors.append({"parameter": name, "signature": signature, "status": response.status_code})
        if errors:
            result.findings.append(
                Finding(
                    title="Database error triggered by a quote character",
                    severity=Severity.MEDIUM,
                    module=self.name,
                    target=url,
                    description=(
                        "A single quote produced a database error signature. "
                        "This suggests unsanitized query input but is not proof of injection."
                    ),
                    confidence=0.4,
                    evidence=[Evidence("http_response", "SQL error signature observed",
                                       {"observations": errors}, "sqli-error-probe")],
                    cwe=("CWE-89",),
                    remediation="Use parameterized queries and suppress database errors.",
                    metadata={"location": url},
                )
            )
        return {"tested_parameters": min(len(params), 10), "error_signatures": errors}

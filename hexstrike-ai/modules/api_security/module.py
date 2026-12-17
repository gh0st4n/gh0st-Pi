"""API security: OpenAPI discovery, GraphQL introspection and JWT analysis."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests

from core import approval as approval_gate
from core.context import AnalysisContext, Evidence, Finding, Severity
from modules.base import ModuleResult, SecurityModule, Timer
from modules.reconnaissance.module import normalize_url

OPENAPI_PATHS = ("/openapi.json", "/swagger.json", "/v3/api-docs", "/api-docs", "/swagger/v1/swagger.json")
WEAK_JWT_SECRETS = ("secret", "password", "changeme", "jwt", "test", "key", "0123456789")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def decode_jwt(token: str) -> Tuple[Dict[str, Any], Dict[str, Any], str]:
    """Decode a JWT without verifying its signature."""
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise ValueError("JWT must have three dot separated segments")
    header = json.loads(_b64url_decode(parts[0]))
    payload = json.loads(_b64url_decode(parts[1]))
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise ValueError("JWT header and payload must be JSON objects")
    return header, payload, parts[2]


def verify_hs256(token: str, secret: str) -> bool:
    parts = token.split(".")
    if len(parts) != 3:
        return False
    expected = hmac.new(secret.encode("utf-8"), f"{parts[0]}.{parts[1]}".encode("ascii"),
                        hashlib.sha256).digest()
    provided = _b64url_decode(parts[2])
    return hmac.compare_digest(expected, provided)


def analyze_jwt_token(token: str, target: str = "") -> List[Finding]:
    findings: List[Finding] = []
    header, payload, signature = decode_jwt(token)
    alg = str(header.get("alg", "")).lower()
    evidence_base = {"algorithm": alg, "claims": sorted(payload), "signature_length": len(signature)}

    if alg == "none" or not signature:
        findings.append(
            Finding(
                title="JWT accepts an unsigned token",
                severity=Severity.CRITICAL,
                module="api_security",
                target=target,
                description="The token declares alg=none or has an empty signature.",
                confidence=0.95,
                evidence=[Evidence("token", "JWT header and signature state", evidence_base, "jwt-analyzer")],
                cwe=("CWE-347",),
                remediation="Reject alg=none and pin the expected algorithm on the verifier.",
                metadata={"location": target or "token"},
            )
        )
    if alg == "hs256":
        for secret in WEAK_JWT_SECRETS:
            if verify_hs256(token, secret):
                findings.append(
                    Finding(
                        title="JWT signed with a weak secret",
                        severity=Severity.HIGH,
                        module="api_security",
                        target=target,
                        description="The HS256 signature matches a common dictionary secret.",
                        confidence=0.95,
                        evidence=[Evidence("token", "Signature verified with a dictionary secret",
                                           {**evidence_base, "matched_word": secret}, "jwt-analyzer")],
                        cwe=("CWE-521", "CWE-347"),
                        remediation="Rotate to a long random signing key stored in a secret manager.",
                        metadata={"location": target or "token"},
                    )
                )
                break
    if "exp" not in payload:
        findings.append(
            Finding(
                title="JWT has no expiry claim",
                severity=Severity.LOW,
                module="api_security",
                target=target,
                description="A token without exp can be replayed indefinitely.",
                confidence=0.9,
                evidence=[Evidence("token", "Payload claims", {"claims": sorted(payload)}, "jwt-analyzer")],
                cwe=("CWE-613",),
                remediation="Add a short exp claim and enforce it on the server.",
                metadata={"location": target or "token"},
            )
        )
    else:
        try:
            lifetime = float(payload["exp"]) - float(payload.get("iat", time.time()))
            if lifetime > 365 * 24 * 3600:
                findings.append(
                    Finding(
                        title="JWT lifetime is longer than one year",
                        severity=Severity.LOW,
                        module="api_security",
                        target=target,
                        description=f"Token lifetime is about {int(lifetime // 86400)} days.",
                        confidence=0.85,
                        evidence=[Evidence("token", "exp minus iat",
                                           {"lifetime_seconds": int(lifetime)}, "jwt-analyzer")],
                        cwe=("CWE-613",),
                        remediation="Use short lived access tokens with refresh tokens.",
                        metadata={"location": target or "token"},
                    )
                )
        except (TypeError, ValueError):
            pass
    kid = str(header.get("kid", ""))
    if kid and any(marker in kid for marker in ("../", "..\\", "/", "\\", "http")):
        findings.append(
            Finding(
                title="JWT header kid contains a path or URL",
                severity=Severity.MEDIUM,
                module="api_security",
                target=target,
                description="A user controlled kid can enable key injection or path traversal.",
                confidence=0.6,
                evidence=[Evidence("token", "kid header value", {"kid": kid[:200]}, "jwt-analyzer")],
                cwe=("CWE-22", "CWE-347"),
                remediation="Resolve keys from a fixed server side key set.",
                metadata={"location": target or "token"},
            )
        )
    return findings


class APISecurityModule(SecurityModule):
    name = "api_security"
    description = "OpenAPI discovery, GraphQL introspection and JWT structural analysis."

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
            data: Dict[str, Any] = {"target": target, "checks": {}}
            url = normalize_url(target, options.get("scheme", "https")) if target else ""

            if options.get("jwt"):
                try:
                    token_findings = analyze_jwt_token(str(options["jwt"]), url or target)
                except (ValueError, json.JSONDecodeError, base64.binascii.Error) as exc:
                    result.errors.append(f"JWT analysis failed: {exc}")
                else:
                    result.findings.extend(token_findings)
                    data["checks"]["jwt"] = {"findings": len(token_findings)}

            if not url:
                result.success = bool(result.findings)
                result.data = data
                result.duration = timer.elapsed
                return self.record(context, result)
            self.enforce_scope(context, url)
            timeout = min(30, int(options.get("timeout", 15)))
            data["checks"]["openapi"] = self._discover_openapi(url, timeout, result, data)
            data["checks"]["graphql"] = self._introspect_graphql(url, timeout, result)

            if options.get("rate_limit"):
                approval_gate.require(context.settings, context.approval, approval_gate.ACTIVE_TESTING)
                data["checks"]["rate_limit"] = self._check_rate_limit(
                    url, timeout, int(options.get("requests", 10)), result
                )
            else:
                data["checks"]["rate_limit"] = "skipped: active test not requested"

            result.data = data
            result.duration = timer.elapsed
            return self.record(context, result)

    def _discover_openapi(self, url: str, timeout: int, result: ModuleResult,
                          data: Dict[str, Any]) -> Dict[str, Any]:
        base = url.rstrip("/")
        for path in OPENAPI_PATHS:
            probe = base + path
            try:
                response = requests.get(probe, timeout=timeout,
                                        headers={"Accept": "application/json",
                                                 "User-Agent": "HexStrike-AI/7.0"})
            except requests.RequestException:
                continue
            if response.status_code != 200 or "json" not in response.headers.get("Content-Type", ""):
                continue
            try:
                spec = response.json()
            except ValueError:
                continue
            if not isinstance(spec, dict) or not ("openapi" in spec or "swagger" in spec):
                continue
            paths = spec.get("paths") if isinstance(spec.get("paths"), dict) else {}
            schemes = {}
            components = spec.get("components") if isinstance(spec.get("components"), dict) else {}
            if isinstance(components.get("securitySchemes"), dict):
                schemes = components["securitySchemes"]
            elif isinstance(spec.get("securityDefinitions"), dict):
                schemes = spec["securityDefinitions"]
            global_security = spec.get("security")
            public_operations: List[str] = []
            if not global_security:
                for route, methods in paths.items():
                    if not isinstance(methods, dict):
                        continue
                    for method, operation in methods.items():
                        if method.startswith("x-") or not isinstance(operation, dict):
                            continue
                        if not operation.get("security"):
                            public_operations.append(f"{method.upper()} {route}")
            record = {
                "url": probe,
                "title": (spec.get("info") or {}).get("title"),
                "version": (spec.get("info") or {}).get("version"),
                "path_count": len(paths),
                "security_schemes": sorted(schemes),
                "public_operations": public_operations[:50],
            }
            data["openapi"] = record
            if public_operations:
                result.findings.append(
                    Finding(
                        title="API operations documented without a security requirement",
                        severity=Severity.INFO,
                        module=self.name,
                        target=url,
                        description="The schema lists operations without a security requirement. Confirm each is meant to be public.",
                        confidence=0.7,
                        evidence=[Evidence("api_schema", "OpenAPI operation security",
                                           {"schema": probe, "operations": public_operations[:20]},
                                           "openapi-parser")],
                        cwe=("CWE-306",),
                        remediation="Declare security requirements for protected operations.",
                        metadata={"location": probe},
                    )
                )
            if not schemes:
                result.findings.append(
                    Finding(
                        title="API schema declares no authentication scheme",
                        severity=Severity.LOW,
                        module=self.name,
                        target=url,
                        description="No securitySchemes are declared in the API schema.",
                        confidence=0.6,
                        evidence=[Evidence("api_schema", "securitySchemes is empty",
                                           {"schema": probe}, "openapi-parser")],
                        cwe=("CWE-306",),
                        remediation="Document the authentication scheme for the API.",
                        metadata={"location": probe},
                    )
                )
            return record
        return {"found": False, "tested": list(OPENAPI_PATHS)}

    def _introspect_graphql(self, url: str, timeout: int, result: ModuleResult) -> Dict[str, Any]:
        query = "{__schema{types{name kind}}}"
        candidates = [url, url.rstrip("/") + "/graphql"]
        for candidate in candidates:
            try:
                response = requests.post(
                    candidate,
                    json={"query": query},
                    timeout=timeout,
                    headers={"Content-Type": "application/json", "User-Agent": "HexStrike-AI/7.0"},
                )
            except requests.RequestException:
                continue
            if response.status_code >= 400:
                continue
            try:
                body = response.json()
            except ValueError:
                continue
            schema = (body.get("data") or {}).get("__schema") if isinstance(body, dict) else None
            if not isinstance(schema, dict):
                continue
            types = schema.get("types") or []
            result.findings.append(
                Finding(
                    title="GraphQL introspection is enabled",
                    severity=Severity.MEDIUM,
                    module=self.name,
                    target=url,
                    description="The endpoint returns its full schema to unauthenticated clients.",
                    confidence=0.9,
                    evidence=[Evidence("api_schema", "Introspection response",
                                       {"endpoint": candidate, "type_count": len(types),
                                        "sample_types": [t.get("name") for t in types[:10]]},
                                       "graphql-introspection")],
                    cwe=("CWE-200",),
                    remediation="Disable introspection in production or restrict it to trusted roles.",
                    metadata={"location": candidate},
                )
            )
            return {"introspection": True, "endpoint": candidate, "type_count": len(types)}
        return {"introspection": False}

    def _check_rate_limit(self, url: str, timeout: int, attempts: int,
                          result: ModuleResult) -> Dict[str, Any]:
        statuses: List[int] = []
        for _ in range(max(1, min(attempts, 25))):
            try:
                statuses.append(requests.get(url, timeout=timeout,
                                             headers={"User-Agent": "HexStrike-AI/7.0"}).status_code)
            except requests.RequestException:
                break
            time.sleep(0.05)
        throttled = any(status == 429 for status in statuses)
        record = {"requests": len(statuses), "statuses": statuses, "throttled": throttled}
        if statuses and not throttled and statuses[-1] < 500:
            result.findings.append(
                Finding(
                    title="No rate limiting observed",
                    severity=Severity.LOW,
                    module=self.name,
                    target=url,
                    description=f"{len(statuses)} rapid requests returned no HTTP 429 response.",
                    confidence=0.5,
                    evidence=[Evidence("http_response", "Rapid request status codes",
                                       record, "rate-limit-check")],
                    cwe=("CWE-770",),
                    remediation="Add per client rate limits and monitor abuse.",
                    metadata={"location": url},
                )
            )
        return record

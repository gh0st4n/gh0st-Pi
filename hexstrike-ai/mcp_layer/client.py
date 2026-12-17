"""HTTP client used by the MCP interface. Only talks to the platform API."""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

import requests

DEFAULT_TIMEOUT = 300


class PlatformClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        *,
        api_token: Optional[str] = None,
        approval_token: Optional[str] = None,
        timeout: int = DEFAULT_TIMEOUT,
        retries: int = 2,
    ) -> None:
        self.base_url = (base_url or os.environ.get("HEXSTRIKE_SERVER_URL", "http://127.0.0.1:8888")).rstrip("/")
        self.api_token = api_token or os.environ.get("HEXSTRIKE_API_TOKEN")
        self.approval_token = approval_token or os.environ.get("HEXSTRIKE_APPROVAL_TOKEN")
        self.timeout = timeout
        self.retries = max(0, retries)
        self.session = requests.Session()

    def _headers(self) -> Dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_token:
            headers["Authorization"] = f"Bearer {self.api_token}"
        return headers

    def _request(self, method: str, path: str, **kwargs: Any) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {**self._headers(), **kwargs.pop("headers", {})}
        last_error: Optional[str] = None
        for attempt in range(self.retries + 1):
            try:
                response = self.session.request(
                    method, url, headers=headers, timeout=self.timeout, **kwargs
                )
            except requests.RequestException as exc:
                last_error = str(exc)
                time.sleep(min(2 ** attempt, 4))
                continue
            if response.status_code >= 400:
                try:
                    payload = response.json()
                except ValueError:
                    payload = {"error": response.text[:500]}
                payload.setdefault("success", False)
                payload["http_status"] = response.status_code
                return payload
            try:
                return response.json()
            except ValueError:
                return {"success": True, "text": response.text}
        return {"success": False, "error": f"Request to {url} failed: {last_error}"}

    def health(self) -> Dict[str, Any]:
        return self._request("GET", "/health")

    def info(self) -> Dict[str, Any]:
        return self._request("GET", "/api/platform/info")

    def run_agent(
        self,
        agent: str,
        target: str = "",
        *,
        options: Optional[Dict[str, Any]] = None,
        approval_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        token = approval_token if approval_token is not None else self.approval_token
        body: Dict[str, Any] = {"target": target, "options": options or {}}
        headers: Dict[str, str] = {}
        if token:
            headers["X-Approval-Token"] = token
        return self._request(
            "POST", f"/api/platform/agents/{agent}/run", json=body, headers=headers
        )

    def run_module(
        self,
        module: str,
        method: str,
        target: str = "",
        *,
        options: Optional[Dict[str, Any]] = None,
        approval_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        token = approval_token if approval_token is not None else self.approval_token
        headers: Dict[str, str] = {}
        if token:
            headers["X-Approval-Token"] = token
        return self._request(
            "POST",
            f"/api/platform/modules/{module}/{method}",
            json={"target": target, "options": options or {}},
            headers=headers,
        )

    def browser(self) -> Dict[str, Any]:
        """Browser engine diagnostics and the available operations."""
        return self._request("GET", "/api/platform/browser")

    def browser_operation(
        self,
        operation: str,
        params: Optional[Dict[str, Any]] = None,
        *,
        target: str = "",
        approvals: Optional[list] = None,
        approval_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run one browser operation such as browser_start or browser_navigate."""
        token = approval_token if approval_token is not None else self.approval_token
        headers: Dict[str, str] = {}
        if token:
            headers["X-Approval-Token"] = token
        return self._request(
            "POST",
            f"/api/platform/browser/{operation}",
            json={
                "target": target,
                "params": params or {},
                "approvals": list(approvals or []),
            },
            headers=headers,
        )

    def get_run(self, run_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/api/platform/runs/{run_id}")

    def get_report(self, run_id: str, fmt: str = "markdown") -> Dict[str, Any]:
        return self._request("GET", f"/api/platform/runs/{run_id}/report", params={"format": fmt})

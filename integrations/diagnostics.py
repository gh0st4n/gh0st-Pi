"""Read-only diagnostics used by CLI commands.

These helpers inspect local services, HexStrike, browser dependencies and Pi
without changing system state. Command handlers live in integrations/cli.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from integrations.common import read_json, read_state_file


def mask_secret_url(url: str) -> str:
    if not url:
        return "(belum dikonfigurasi)"
    return re.sub(r"(?i)(key|token|secret|password)=([^&]+)", r"\1=***", url)


def http_json(url: str, timeout: int = 3, token: Optional[str] = None) -> Tuple[bool, Any]:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(1024 * 1024).decode("utf-8", errors="replace")
            try:
                return True, json.loads(raw)
            except ValueError:
                return True, raw[:200]
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return False, str(getattr(exc, "reason", exc))


def sv_conf(paths: Dict[str, str]) -> Dict[str, str]:
    return read_state_file(Path(paths["SV"]) / "conf")


def llama_state(paths: Dict[str, str]) -> Dict[str, Any]:
    conf = sv_conf(paths)
    port = conf.get("PORT") or paths.get("PORT", "8080")
    url = f"http://127.0.0.1:{port}"
    ready = False
    models: List[str] = []
    ok, data = http_json(f"{url}/v1/models", timeout=2)
    if ok and isinstance(data, dict) and isinstance(data.get("data"), list):
        ready = True
        models = [str(item.get("id")) for item in data["data"] if isinstance(item, dict)]
    sv_status = ""
    try:
        proc = subprocess.run(
            ["sv", "status", paths["SV"]],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=5,
        )
        sv_status = (proc.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        sv_status = "sv tidak tersedia"
    model_file = conf.get("MODEL_FILE") or paths.get("DEFAULT_MODEL_FILE", "")
    model_path = Path(conf.get("MODELS_DIR") or paths["LLAMA_MODELS"]) / model_file if model_file else None
    return {
        "service_status": sv_status,
        "ready": ready,
        "url": url,
        "port": port,
        "conf": conf,
        "model_file": model_file,
        "model_exists": bool(model_path and model_path.is_file()),
        "served_models": models,
    }


def router_state(paths: Dict[str, str]) -> Dict[str, Any]:
    port = paths.get("ROUTER_PORT", "8090")
    url = f"http://127.0.0.1:{port}/health"
    ok, data = http_json(url, timeout=2)
    detail: Dict[str, Any] = {}
    if ok and isinstance(data, dict):
        detail = {
            "service": data.get("service"),
            "strategy": data.get("strategy"),
            "priority": data.get("priority"),
            "tiers": data.get("tiers"),
        }
    healthy = bool(ok and detail.get("service") == "gh0st-router")
    return {"url": url, "healthy": healthy, "detail": detail if ok else data}


def hexstrike_state(paths: Dict[str, str]) -> Dict[str, Any]:
    port = paths.get("HEX_PORT", "8888")
    url = f"http://127.0.0.1:{port}/health"
    token = os.environ.get("HEXSTRIKE_API_TOKEN")
    ok, data = http_json(url, timeout=2, token=token)
    health: Dict[str, Any] = {}
    if ok and isinstance(data, dict):
        health = {
            "status": data.get("status"),
            "version": data.get("version"),
            "mode": data.get("mode"),
            "tools_available": data.get("tools_available"),
        }
    return {"url": url, "healthy": ok, "detail": health if ok else data}


def browser_diagnostics(paths: Dict[str, str]) -> Dict[str, Any]:
    firefox = shutil.which("firefox")
    geckodriver = shutil.which("geckodriver")
    venv_python = Path(paths["HEX_ENV"]) / "bin" / "python"
    selenium_version: Optional[str] = None
    selenium_checked = False
    if venv_python.is_file():
        selenium_checked = True
        try:
            proc = subprocess.run(
                [str(venv_python), "-c", "import selenium; print(selenium.__version__)"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, timeout=15,
            )
            if proc.returncode == 0:
                selenium_version = (proc.stdout or "").strip() or "terpasang"
        except (OSError, subprocess.SubprocessError):
            pass
    api: Dict[str, Any] = {}
    hex_health = hexstrike_state(paths)
    if hex_health["healthy"]:
        token = os.environ.get("HEXSTRIKE_API_TOKEN")
        ok, data = http_json(
            f"http://127.0.0.1:{paths.get('HEX_PORT', '8888')}/api/platform/browser",
            timeout=5, token=token,
        )
        api = {"reachable": ok, "detail": data if not ok else {
            "available": (data.get("diagnostics") or {}).get("available")
            if isinstance(data, dict) else None,
            "keys": sorted(data.keys()) if isinstance(data, dict) else [],
        }}
    else:
        api = {"reachable": False, "detail": "HexStrike API belum berjalan (opsional untuk cek lokal)"}
    available = bool(firefox and (geckodriver or firefox) and selenium_version)
    return {
        "firefox": firefox or "(tidak ditemukan)",
        "geckodriver": geckodriver or "(tidak ditemukan)",
        "selenium": selenium_version or ("tidak terpasang" if selenium_checked else "venv HexStrike belum ada"),
        "available": available and bool(geckodriver),
        "api": api,
    }


def pi_status(paths: Dict[str, str]) -> Dict[str, Any]:
    home = Path(os.environ.get("HOME") or paths["HOME"])
    pi_bin = shutil.which("pi")
    if not pi_bin:
        candidate = home / ".local" / "bin" / "pi"
        if candidate.is_file():
            pi_bin = str(candidate)
    version = ""
    if pi_bin:
        try:
            proc = subprocess.run(
                [pi_bin, "--version"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, timeout=10,
                env={**os.environ, "PI_OFFLINE": "1", "PI_TELEMETRY": "0"},
            )
            version = (proc.stdout or "").strip().splitlines()[0] if proc.stdout.strip() else ""
        except (OSError, subprocess.SubprocessError):
            pass
    settings = read_json(home / ".pi" / "agent" / "settings.json", default={}) or {}
    settings = settings if isinstance(settings, dict) else {}
    packages = settings.get("packages")
    mcp_conf = read_json(home / ".pi" / "agent" / "mcp.json", default={}) or {}
    mcp_servers = sorted((mcp_conf.get("mcpServers") or {}).keys()) if isinstance(mcp_conf, dict) else []
    models_conf = read_json(home / ".pi" / "agent" / "models.json", default={}) or {}
    model_providers: List[str] = []
    if isinstance(models_conf, dict) and isinstance(models_conf.get("providers"), dict):
        model_providers = sorted(models_conf["providers"].keys())
    return {
        "binary": pi_bin or "(tidak ditemukan)",
        "version": version,
        "packages": packages if isinstance(packages, list) else [],
        "mcp_servers": mcp_servers,
        "model_providers": model_providers,
        "default_provider": str(settings.get("defaultProvider") or ""),
        "default_model": str(settings.get("defaultModel") or ""),
    }

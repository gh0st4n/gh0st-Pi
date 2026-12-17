"""MCP controller: lifecycle, health checks, Pi sync and logs.

No MCP server starts at boot or on import. Servers are enabled explicitly and
Pi connects to stdio servers on demand.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from integrations.common import (
    ensure_parent,
    resolve_paths,
    write_json,
)
from .registry import MCPServer, MCPRegistry, MCPRegistryError, load_registry


class MCPController:
    def __init__(
        self,
        registry: Optional[MCPRegistry] = None,
        *,
        paths: Optional[Dict[str, str]] = None,
        pi_bin: Optional[str] = None,
        runner: Optional[Callable[..., subprocess.CompletedProcess]] = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.paths = paths or resolve_paths()
        self.registry = registry or load_registry(paths=self.paths)
        self.pi_bin = pi_bin
        self._runner = runner or subprocess.run
        self._sleep = sleep

    # -- queries ----------------------------------------------------------
    def list_servers(self) -> List[Dict[str, Any]]:
        result = []
        for name in self.registry.names():
            server = self.registry.servers[name]
            item = server.to_dict()
            item["pi_enabled"] = server.pi_enabled
            item["has_service"] = bool(server.service)
            result.append(item)
        return result

    def status(self) -> List[Dict[str, Any]]:
        items = []
        for name in self.registry.names():
            server = self.registry.servers[name]
            row: Dict[str, Any] = {
                "name": name,
                "enabled": server.enabled,
                "kind": server.kind,
                "description": server.description,
            }
            if server.service:
                proc = self._service_state(server)
                row["process"] = proc
                if server.service.get("health_url"):
                    ok, detail = self._health(server.service["health_url"])
                    row["health"] = {"ok": ok, "detail": detail}
            if server.pi:
                row["pi"] = {
                    "command": server.pi_command,
                    "command_found": self._command_found(server.pi_command),
                }
            items.append(row)
        return items

    # -- enable / disable -------------------------------------------------
    def enable(self, name: str, *, sync: bool = True) -> Dict[str, Any]:
        server = self.registry.get(name)
        if server.kind == "note" or not server.pi:
            detail = f" Catatan: {server.note}" if server.note else ""
            raise MCPRegistryError(
                f"Server '{name}' tidak punya konfigurasi MCP yang bisa diaktifkan."
                f"{detail} Pakai server yang punya blok 'pi'."
            )
        self.registry.set_enabled(name, True)
        result: Dict[str, Any] = {"name": name, "enabled": True}
        if sync:
            result["pi_sync"] = self.sync_pi()
        return result

    def disable(self, name: str, *, sync: bool = True) -> Dict[str, Any]:
        server = self.registry.set_enabled(name, False)
        result: Dict[str, Any] = {"name": name, "enabled": False}
        if sync:
            result["pi_sync"] = self.sync_pi()
        return result

    # -- process helpers --------------------------------------------------
    @staticmethod
    def _command_found(command: str) -> bool:
        if not command:
            return False
        if "/" in command:
            path = Path(command)
            return path.is_file() and os.access(path, os.X_OK)
        return shutil.which(command) is not None

    def _service_state(self, server: MCPServer) -> Dict[str, Any]:
        pid_file = Path(server.service.get("pid_file") or "")
        info = self._read_pid_file(pid_file)
        if not info:
            return {"running": False, "pid": None}
        pid = info.get("pid")
        if not isinstance(pid, int) or not self._pid_alive(pid):
            return {"running": False, "pid": pid, "stale": True}
        if not self._pid_matches(pid, info.get("command") or [], server.name):
            return {"running": False, "pid": pid, "unverified": True}
        return {"running": True, "pid": pid}

    @staticmethod
    def _read_pid_file(path: Path) -> Optional[Dict[str, Any]]:
        try:
            raw = path.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except ValueError:
            return None

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        # A zombie still answers kill(0); treat it as stopped.
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
            state = stat.rsplit(")", 1)[1].split()[0]
            if state == "Z":
                return False
        except (OSError, IndexError):
            pass
        return True

    @staticmethod
    def _pid_matches(pid: int, command: List[str], name: str) -> bool:
        try:
            raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            return False
        cmdline = raw.replace(b"\x00", b" ").decode("utf-8", errors="replace").lower()
        if not cmdline.strip():
            return False
        tokens = {Path(token).name.lower() for token in command if token}
        tokens.add(name.lower())
        return any(token and token in cmdline for token in tokens)

    def _health(self, url: str, timeout: int = 3) -> tuple[bool, str]:
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                body = response.read(4096).decode("utf-8", errors="replace")
                status = getattr(response, "status", 200)
            if 200 <= status < 300:
                return True, f"HTTP {status} {body[:160]}"
            return False, f"HTTP {status}"
        except urllib.error.HTTPError as exc:
            return False, f"HTTP {exc.code}"
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            reason = getattr(exc, "reason", exc)
            return False, f"tidak bisa dihubungi ({reason})"

    def _tail(self, path: Path, lines: int = 15) -> str:
        try:
            content = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        return "\n".join(content[-lines:])

    # -- lifecycle --------------------------------------------------------
    def start(self, name: str) -> Dict[str, Any]:
        server = self.registry.get(name)
        service = server.service
        if not service or not service.get("command"):
            raise MCPRegistryError(
                f"Server '{name}' tidak punya lifecycle service; server stdio dimulai oleh Pi saat dipakai."
            )
        command = list(service["command"])
        if not self._command_found(command[0]):
            raise MCPRegistryError(f"Perintah start tidak ditemukan/tidak executable: {command[0]}")

        state = self._service_state(server)
        if state.get("running"):
            return {"name": name, "started": False, "already_running": True,
                    "pid": state["pid"]}

        pid_file = Path(service.get("pid_file") or "")
        log_file = Path(service.get("log_file") or "")
        if not str(pid_file) or not str(log_file):
            raise MCPRegistryError(f"Server '{name}' belum punya pid_file/log_file di registry")
        ensure_parent(pid_file)
        ensure_parent(log_file)
        if pid_file.exists():
            try:
                pid_file.unlink()
            except OSError:
                pass

        with log_file.open("ab") as log_handle:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                cwd=str(Path(self.paths.get("HOME") or Path.home())),
            )
        write_json(pid_file, {
            "pid": process.pid,
            "command": command,
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }, mode=0o600)

        timeout = int(service.get("start_timeout", 15))
        health_url = service.get("health_url")
        if health_url:
            deadline = time.monotonic() + timeout
            last = ""
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    self._discard_pid_file(pid_file)
                    tail = self._tail(log_file)
                    return {"name": name, "started": False, "error":
                            f"Proses berhenti dengan kode {process.returncode}. Log terakhir: {tail}"}
                ok, detail = self._health(health_url, timeout=2)
                if ok:
                    return {"name": name, "started": True, "pid": process.pid,
                            "health": detail}
                last = detail
                self._sleep(0.25)
            self._terminate(process)
            self._discard_pid_file(pid_file)
            tail = self._tail(log_file)
            return {"name": name, "started": False, "pid": process.pid,
                    "error": f"Health check belum siap setelah {timeout}s ({last}). "
                             f"Proses dihentikan. Log: {tail}"}
        self._sleep(0.2)
        if process.poll() is not None:
            self._discard_pid_file(pid_file)
            tail = self._tail(log_file)
            return {"name": name, "started": False,
                    "error": f"Proses berhenti dengan kode {process.returncode}. Log: {tail}"}
        return {"name": name, "started": True, "pid": process.pid}

    @staticmethod
    def _discard_pid_file(pid_file: Path) -> None:
        try:
            pid_file.unlink()
        except OSError:
            pass

    @staticmethod
    def _terminate(process: Any) -> None:
        """Stop a process that started but never became healthy."""
        if process.poll() is not None:
            return
        try:
            process.terminate()
            process.wait(timeout=3)
            return
        except Exception:
            pass
        try:
            process.kill()
            process.wait(timeout=2)
        except Exception:
            pass

    def stop(self, name: str) -> Dict[str, Any]:
        server = self.registry.get(name)
        service = server.service
        if not service:
            raise MCPRegistryError(f"Server '{name}' tidak punya lifecycle service.")
        pid_file = Path(service.get("pid_file") or "")
        info = self._read_pid_file(pid_file)
        if not info:
            return {"name": name, "stopped": False, "already_stopped": True}
        pid = info.get("pid")
        if not isinstance(pid, int) or not self._pid_alive(pid):
            try:
                pid_file.unlink()
            except OSError:
                pass
            return {"name": name, "stopped": False, "already_stopped": True}
        if not self._pid_matches(pid, info.get("command") or [], server.name):
            raise MCPRegistryError(
                f"PID {pid} di {pid_file} bukan proses server '{name}'; tidak dihentikan."
            )
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as exc:
            raise MCPRegistryError(f"Gagal menghentikan PID {pid}: {exc}") from None
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and self._pid_alive(pid):
            self._sleep(0.2)
        if self._pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline and self._pid_alive(pid):
                self._sleep(0.1)
        if self._pid_alive(pid):
            raise MCPRegistryError(
                f"PID {pid} masih hidup setelah SIGKILL; periksa manual."
            )
        self._discard_pid_file(pid_file)
        return {"name": name, "stopped": True, "pid": pid}

    def restart(self, name: str) -> Dict[str, Any]:
        stopped = self.stop(name)
        started = self.start(name)
        return {"name": name, "stop": stopped, "start": started}

    def logs(self, name: str, lines: int = 60) -> str:
        server = self.registry.get(name)
        log_file = server.service.get("log_file") if server.service else ""
        if not log_file:
            raise MCPRegistryError(f"Server '{name}' tidak punya file log.")
        path = Path(log_file)
        if not path.is_file():
            return f"(log belum ada: {path})"
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(content[-max(1, lines):])

    def test(self, name: str) -> Dict[str, Any]:
        server = self.registry.get(name)
        checks: List[Dict[str, Any]] = []
        if server.pi:
            command = server.pi_command
            checks.append({
                "name": "pi_command",
                "ok": self._command_found(command),
                "detail": command or "(kosong)",
            })
            for arg in server.pi.get("args") or []:
                if arg.startswith("/") and arg.endswith((".py", ".js", ".sh")):
                    exists = Path(arg).is_file()
                    checks.append({"name": f"file:{Path(arg).name}", "ok": exists, "detail": arg})
        if server.service and server.service.get("health_url"):
            ok, detail = self._health(server.service["health_url"])
            checks.append({"name": "health", "ok": ok, "detail": detail})
        if not checks:
            checks.append({
                "name": "configured",
                "ok": False,
                "detail": server.note or "Server belum dikonfigurasi untuk pengecekan.",
            })
        return {"name": name, "ok": all(item["ok"] for item in checks), "checks": checks}

    # -- Pi sync ----------------------------------------------------------
    def _resolve_pi(self) -> Optional[str]:
        if self.pi_bin:
            return self.pi_bin if self._command_found(self.pi_bin) else None
        env_bin = os.environ.get("GH0ST_PI_BIN")
        if env_bin and self._command_found(env_bin):
            return env_bin
        found = shutil.which("pi")
        if found:
            return found
        candidate = Path(self.paths.get("HOME") or Path.home()) / ".local" / "bin" / "pi"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
        return None

    def _run_pi(self, pi_bin: str, args: List[str]) -> subprocess.CompletedProcess:
        return self._runner(
            [pi_bin, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
            env=os.environ.copy(),
        )

    def _pi_add_args(self, server: MCPServer) -> List[str]:
        pi = server.pi
        args: List[str] = ["mcp", "add", server.name]
        if pi.get("exposure"):
            args += ["--exposure", str(pi["exposure"])]
        if server.description:
            args += ["--description", server.description]
        for key, value in sorted((pi.get("env") or {}).items()):
            args += ["--env", f"{key}={value}"]
        if pi.get("url"):
            args += ["--url", str(pi["url"])]
            if pi.get("bearer_token_env_var"):
                args += ["--bearer-token-env-var", str(pi["bearer_token_env_var"])]
            return args
        args += ["--", str(pi.get("command") or "")]
        args += [str(item) for item in (pi.get("args") or [])]
        return args

    def sync_pi(self) -> Dict[str, Any]:
        """Add enabled MCP servers to Pi and remove disabled gh0st-pi entries."""
        pi_bin = self._resolve_pi()
        desired: List[MCPServer] = []
        skipped: List[Dict[str, str]] = []
        for server in self.registry.pi_servers():
            problem = None
            if server.pi.get("url"):
                pass
            else:
                command = server.pi_command
                if not self._command_found(command):
                    problem = f"perintah tidak ditemukan: {command}"
                if not problem:
                    for arg in server.pi.get("args") or []:
                        if arg.startswith("/") and arg.endswith((".py", ".js", ".sh")) and not Path(arg).is_file():
                            problem = f"file argumen tidak ditemukan: {arg}"
                            break
            if problem:
                skipped.append({"name": server.name, "reason": problem})
            else:
                desired.append(server)

        desired_names = [server.name for server in desired]
        previous = self.registry.managed()
        removed = [name for name in previous if name not in desired_names]

        if not pi_bin:
            return {
                "ok": False,
                "synced": False,
                "message": "Perintah 'pi' tidak ditemukan; Pi MCP config tidak diubah.",
                "desired": desired_names,
                "skipped": skipped,
            }

        messages: List[str] = []
        failed: List[str] = []
        added: List[str] = []
        for name in removed:
            proc = self._run_pi(pi_bin, ["mcp", "remove", name])
            if proc.returncode == 0:
                messages.append(f"pi mcp remove {name}: OK")
            else:
                messages.append(
                    f"pi mcp remove {name}: gagal ({(proc.stderr or proc.stdout or '').strip()[:200]})"
                )
        for server in desired:
            proc = self._run_pi(pi_bin, self._pi_add_args(server))
            if proc.returncode == 0:
                added.append(server.name)
                messages.append(f"pi mcp add {server.name}: OK")
            else:
                failed.append(server.name)
                messages.append(
                    f"pi mcp add {server.name}: gagal ({(proc.stderr or proc.stdout or '').strip()[:200]})"
                )
        # Keep a previously managed name when its add failed, so a later sync
        # can still remove a stale entry from Pi.
        kept = [name for name in previous if name in failed]
        self.registry.set_managed(sorted(set(added) | set(kept)))
        return {
            "ok": not failed,
            "synced": True,
            "added": added,
            "removed": removed,
            "failed": failed,
            "skipped": skipped,
            "messages": messages,
        }

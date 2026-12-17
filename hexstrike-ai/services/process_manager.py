"""Safe process execution: argv lists only, timeouts, output caps."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

from core.exceptions import ToolExecutionError, ToolTimeout

_SECRET_ENV_MARKERS = ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "APIKEY")


@dataclass
class ProcessResult:
    argv: List[str]
    exit_code: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    duration: float = 0.0
    timed_out: bool = False
    truncated: bool = False
    error: Optional[str] = None
    cwd: Optional[str] = None
    metadata: Dict[str, object] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.error is None and not self.timed_out and self.exit_code == 0

    def to_dict(self) -> Dict[str, object]:
        return {
            "argv": self.argv,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "duration": round(self.duration, 3),
            "timed_out": self.timed_out,
            "truncated": self.truncated,
            "error": self.error,
            "success": self.success,
        }


def _clean_env(overrides: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Inherit only harmless environment variables."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
    }
    for key, value in (overrides or {}).items():
        if not key or "=" in key or "\n" in str(value) or "\x00" in str(value):
            continue
        env[str(key)] = str(value)
    return env


def scrub_environment(env: Mapping[str, str]) -> Dict[str, str]:
    """Drop credential-like variables before passing env to a child process."""
    return {
        key: value
        for key, value in env.items()
        if not any(marker in key.upper() for marker in _SECRET_ENV_MARKERS)
    }


class ProcessManager:
    """Runs external tools in a controlled way. Never uses a shell."""

    def __init__(
        self,
        *,
        default_timeout: int = 300,
        max_output_bytes: int = 1_000_000,
        env_overrides: Optional[Mapping[str, str]] = None,
    ) -> None:
        self.default_timeout = max(1, int(default_timeout))
        self.max_output_bytes = max(1024, int(max_output_bytes))
        self.env_overrides = dict(env_overrides or {})

    def run(
        self,
        argv: Sequence[str],
        *,
        timeout: Optional[int] = None,
        cwd: Optional[Path] = None,
        env: Optional[Mapping[str, str]] = None,
    ) -> ProcessResult:
        if not argv:
            raise ToolExecutionError("Command argv must not be empty")
        cleaned: List[str] = []
        for part in argv:
            text = str(part)
            if "\x00" in text:
                raise ToolExecutionError("Command argument contains a null byte")
            cleaned.append(text)
        if not cleaned[0]:
            raise ToolExecutionError("Command name must not be empty")

        limit = max(1, int(timeout or self.default_timeout))
        workdir = str(cwd) if cwd else None
        if workdir and not Path(workdir).is_dir():
            raise ToolExecutionError(f"Working directory does not exist: {workdir}")

        child_env = scrub_environment(_clean_env({**self.env_overrides, **(env or {})}))
        started = time.monotonic()
        proc = subprocess.Popen(
            cleaned,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            cwd=workdir,
            env=child_env,
            start_new_session=True,
            text=False,
        )
        timed_out = False
        try:
            raw_out, raw_err = proc.communicate(timeout=limit)
        except subprocess.TimeoutExpired:
            timed_out = True
            self._terminate(proc)
            raw_out, raw_err = proc.communicate()
        duration = time.monotonic() - started

        stdout, out_cut = self._decode(raw_out)
        stderr, err_cut = self._decode(raw_err)
        result = ProcessResult(
            argv=cleaned,
            exit_code=proc.returncode,
            stdout=stdout,
            stderr=stderr,
            duration=duration,
            timed_out=timed_out,
            truncated=out_cut or err_cut,
            cwd=workdir,
        )
        if timed_out:
            result.error = f"Process exceeded the {limit}s timeout"
        return result

    @staticmethod
    def _terminate(proc: subprocess.Popen) -> None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                proc.kill()

    def _decode(self, raw: Optional[bytes]) -> tuple[str, bool]:
        if not raw:
            return "", False
        truncated = len(raw) > self.max_output_bytes
        payload = raw[: self.max_output_bytes]
        text = payload.decode("utf-8", errors="replace")
        if truncated:
            text += f"\n[output truncated at {self.max_output_bytes} bytes]"
        return text, truncated

    def run_or_raise(self, argv: Sequence[str], **kwargs) -> ProcessResult:
        result = self.run(argv, **kwargs)
        if result.timed_out:
            raise ToolTimeout(result.error or "Tool timed out", details={"argv": list(argv)})
        if result.error:
            raise ToolExecutionError(result.error, details={"argv": list(argv)})
        return result

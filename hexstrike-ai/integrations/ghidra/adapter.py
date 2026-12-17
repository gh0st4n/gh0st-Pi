"""Ghidra headless integration with a shipped function export script."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from core.exceptions import ParseError
from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult

SCRIPT_NAME = "export_functions.py"


class GhidraAdapter(ToolAdapter):
    name = "ghidra"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = "analyzeHeadless"
    description = "Headless import and function export through a Ghidra post script."
    risk = "medium"
    timeout = 1200
    parser = "ghidra"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec("binary", "path", required=True, description="Local binary to import"),
            ParameterSpec("output_dir", "dir", required=False, default="",
                          description="Directory for the exported function list"),
        )

    @classmethod
    def headless_path(cls) -> Optional[str]:
        home = os.environ.get("GHIDRA_HOME")
        if home:
            candidate = Path(home) / "support" / "analyzeHeadless"
            if candidate.is_file():
                return str(candidate)
        return shutil.which("analyzeHeadless")

    def available(self) -> bool:
        return self.enabled and bool(self.headless_path())

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        headless = self.headless_path()
        if not headless:
            from core.exceptions import ToolUnavailable

            raise ToolUnavailable("Ghidra analyzeHeadless was not found. Set GHIDRA_HOME.")
        output_dir = Path(params.get("output_dir") or tempfile.mkdtemp(prefix="hexstrike_ghidra_"))
        output_dir.mkdir(parents=True, exist_ok=True)
        project_dir = Path(tempfile.mkdtemp(prefix="hexstrike_ghidra_proj_"))
        self._output_file = output_dir / f"{Path(params['binary']).name}.functions.json"
        script_dir = Path(__file__).resolve().parent / "scripts"
        return [
            headless,
            str(project_dir),
            "hexstrike_project",
            "-import", params["binary"],
            "-scriptPath", str(script_dir),
            "-postScript", SCRIPT_NAME, str(self._output_file),
            "-deleteProject",
            "-analysisTimeoutPerFile", "600",
        ]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        output_file: Optional[Path] = getattr(self, "_output_file", None)
        if not output_file or not output_file.exists():
            raise ParseError(
                "Ghidra did not write the function export; check the headless log",
                details={"stdout_tail": result.stdout[-800:]},
            )
        try:
            data = json.loads(output_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ParseError(f"Cannot read Ghidra export: {exc}") from exc
        functions: List[Dict[str, Any]] = data.get("functions", [])
        return {
            "binary": params.get("binary"),
            "program": data.get("program"),
            "language": data.get("language"),
            "image_base": data.get("image_base"),
            "functions": functions,
            "function_count": len(functions),
            "artifact": str(output_file),
        }

"""Reverse engineering: static binary analysis with available local tools."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from config import get_settings
from core.context import AnalysisContext, Evidence, Finding, Severity
from modules.base import ModuleResult, SecurityModule, Timer
from modules.reverse_engineering.binary import BinaryInfo, inspect_binary

_SECRET_PATTERNS = (
    (re.compile(r"(?i)(password|passwd|pwd)\s*[=:]\s*(\S{3,64})"), "hardcoded password"),
    (re.compile(r"(?i)(api[_-]?key|token|secret)\s*[=:]\s*(\S{6,128})"), "hardcoded secret"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "embedded private key"),
)


class BinaryAnalysisModule(SecurityModule):
    name = "reverse_engineering"
    description = "Binary metadata, strings, disassembly, protections and function recovery."
    requires_tools = ("strings", "objdump", "radare2", "ghidra", "gdb", "pwntools", "angr",
                      "binwalk", "checksec")

    @staticmethod
    def _protection_findings(info: BinaryInfo, target: str) -> List[Finding]:
        findings: List[Finding] = []
        protections = info.protections
        if protections.get("executable_stack") is True:
            findings.append(
                Finding(
                    title="Executable stack (missing NX)",
                    severity=Severity.MEDIUM,
                    module="reverse_engineering",
                    target=target,
                    description="The ELF requests an executable stack, which makes injected shellcode easier to run.",
                    confidence=0.9,
                    evidence=[
                        Evidence("binary_header", "PT_GNU_STACK has the execute flag",
                                 {"format": info.format, "bits": info.bits}, "elf-parser")
                    ],
                    cwe=("CWE-693",),
                    remediation="Build with -z noexecstack and enable NX in the toolchain.",
                    metadata={"location": info.path},
                )
            )
        if protections.get("pie") is False:
            findings.append(
                Finding(
                    title="Binary is not position independent",
                    severity=Severity.LOW,
                    module="reverse_engineering",
                    target=target,
                    description="ET_EXEC binaries load at fixed addresses, which simplifies ROP and return-to-libc.",
                    confidence=0.85,
                    evidence=[
                        Evidence("binary_header", "ELF type is ET_EXEC",
                                 {"entry": info.entry}, "elf-parser")
                    ],
                    cwe=("CWE-693",),
                    remediation="Compile with -fPIE -pie.",
                    metadata={"location": info.path},
                )
            )
        if info.format == "elf" and protections.get("relro") is not True:
            findings.append(
                Finding(
                    title="Binary lacks RELRO segmentation",
                    severity=Severity.LOW,
                    module="reverse_engineering",
                    target=target,
                    description="Without GNU_RELRO the GOT can be overwritten more easily.",
                    confidence=0.8,
                    evidence=[Evidence("binary_header", "PT_GNU_RELRO is absent", {}, "elf-parser")],
                    cwe=("CWE-693",),
                    remediation="Link with -Wl,-z,relro,-z,now.",
                    metadata={"location": info.path},
                )
            )
        return findings

    @staticmethod
    def _secret_findings(strings: List[str], target: str) -> List[Finding]:
        findings: List[Finding] = []
        seen: set = set()
        for line in strings:
            for pattern, label in _SECRET_PATTERNS:
                if not pattern.search(line):
                    continue
                if label in seen:
                    continue
                seen.add(label)
                findings.append(
                    Finding(
                        title=f"Possible {label} in binary strings",
                        severity=Severity.LOW,
                        module="reverse_engineering",
                        target=target,
                        description=(
                            f"A printable string looks like a {label}. Review the value and remove "
                            "embedded credentials from the build."
                        ),
                        confidence=0.35,
                        evidence=[
                            Evidence("string", f"String matched the {label} pattern",
                                     {"sample": line[:120]}, "strings")
                        ],
                        cwe=("CWE-798",),
                        remediation="Load secrets from a protected store at runtime.",
                        metadata={"location": "binary strings"},
                    )
                )
        return findings

    def analyze(
        self,
        context: AnalysisContext,
        binary: str,
        options: Optional[Dict[str, Any]] = None,
    ) -> ModuleResult:
        options = options or {}
        timer = Timer()
        with timer:
            result = ModuleResult(module=self.name)
            info = inspect_binary(binary)
            data: Dict[str, Any] = {"binary": info.to_dict(), "tools": {}}
            result.findings.extend(self._protection_findings(info, binary))

            strings_result = self.run_tool(context, "strings", {"binary": info.path, "min_length": 6}, result)
            captured_strings: List[str] = []
            if strings_result:
                data["tools"]["strings"] = {
                    "count": strings_result.parsed.get("count", 0),
                    "interesting": strings_result.parsed.get("interesting", []),
                }
                captured_strings = strings_result.parsed.get("interesting", []) or strings_result.parsed.get("strings", [])[:200]
                result.findings.extend(self._secret_findings(captured_strings, binary))

            for tool_name, params in (
                ("objdump", {"binary": info.path}),
                ("radare2", {"binary": info.path, "analysis_level": options.get("analysis_level", "aa")}),
                ("checksec", {"binary": info.path}),
                ("binwalk", {"binary": info.path}),
            ):
                tool_result = self.run_tool(context, tool_name, params, result)
                if tool_result is None:
                    continue
                parsed = dict(tool_result.parsed)
                if tool_name == "radare2":
                    functions = parsed.get("functions", [])
                    parsed["functions"] = functions[:200]
                    if functions:
                        result.findings.append(
                            Finding(
                                title=f"{len(functions)} functions recovered by static analysis",
                                severity=Severity.INFO,
                                module=self.name,
                                target=binary,
                                description="Static analysis enumerated the function table for manual review.",
                                confidence=0.7,
                                evidence=[
                                    Evidence("static_analysis", "radare2 aflj output",
                                             {"sample": [f.get("name") for f in functions[:20]]}, "radare2")
                                ],
                                metadata={"location": info.path},
                            )
                        )
                if tool_name == "checksec" and parsed.get("protections"):
                    data["checksec"] = parsed["protections"]
                data["tools"][tool_name] = {
                    "success": tool_result.success,
                    "parsed": parsed,
                    "error": tool_result.error,
                }

            if options.get("run_gdb"):
                gdb_result = self.run_tool(
                    context, "gdb", {"binary": info.path, "commands": "info functions"}, result
                )
                if gdb_result:
                    data["tools"]["gdb"] = gdb_result.parsed
            else:
                result.skipped_tools.append("gdb")

            artifact = self._write_artifact(context, info, data)
            if artifact:
                data["artifact"] = artifact
            result.data = data
        result.duration = timer.elapsed
        return self.record(context, result)

    @staticmethod
    def _write_artifact(context: AnalysisContext, info: BinaryInfo, data: Dict[str, Any]) -> Optional[str]:
        settings = context.settings or get_settings()
        settings.ensure_dirs()
        path = settings.artifacts_dir / f"{context.run_id}-{info.sha256[:12]}-binary.json"
        try:
            path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        except OSError:
            return None
        return context.add_artifact(path)

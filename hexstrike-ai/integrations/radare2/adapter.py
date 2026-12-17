"""Radare2 integration: JSON output for info, imports and functions."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Tuple

from integrations.base import ParameterSpec, ToolAdapter
from services.process_manager import ProcessResult


def parse_json_stream(text: str) -> List[Any]:
    """Decode consecutive JSON documents printed by r2 commands."""
    decoder = json.JSONDecoder()
    documents: List[Any] = []
    position = 0
    length = len(text)
    while position < length:
        char = text[position]
        if char not in "{[":
            position += 1
            continue
        try:
            value, end = decoder.raw_decode(text, position)
        except json.JSONDecodeError:
            position += 1
            continue
        documents.append(value)
        position = end
    return documents


class Radare2Adapter(ToolAdapter):
    name = "radare2"
    category = "reverse_engineering"
    domain = "reverse_engineering"
    binary = "r2"
    description = "Static analysis and function listing through the r2 JSON API."
    risk = "low"
    timeout = 300
    parser = "radare2"

    @classmethod
    def parameter_specs(cls) -> Tuple[ParameterSpec, ...]:
        return (
            ParameterSpec("binary", "path", required=True, description="Local binary to analyze"),
            ParameterSpec("analysis_level", "string", default="aa",
                          choices=("aaa", "aa", "aac"),
                          description="r2 analysis command depth"),
        )

    def build_command(self, params: Mapping[str, Any]) -> List[str]:
        commands = f"{params['analysis_level']};ij;iij;aflj"
        return [
            "r2", "-q", "-e", "scr.color=0", "-e", "bin.relocs.apply=true",
            "-c", commands, "-c", "q", params["binary"],
        ]

    def parse(self, result: ProcessResult, params: Mapping[str, Any]) -> Dict[str, Any]:
        documents = parse_json_stream(result.stdout)
        info: Dict[str, Any] = {}
        imports: List[Any] = []
        functions: List[Dict[str, Any]] = []
        for document in documents:
            if isinstance(document, dict) and ("arch" in document or "bin" in document):
                info = document
            elif isinstance(document, list) and document and isinstance(document[0], dict):
                if "offset" in document[0] and "name" in document[0]:
                    functions = document
                elif "name" in document[0]:
                    imports = document
        normalized = [
            {
                "name": fn.get("name"),
                "offset": fn.get("offset"),
                "size": fn.get("size"),
                "nbbs": fn.get("nbbs"),
                "type": fn.get("type"),
            }
            for fn in functions
        ]
        return {
            "binary": params.get("binary"),
            "arch": info.get("arch"),
            "bits": info.get("bits"),
            "os": info.get("os"),
            "stripped": info.get("stripped"),
            "imports": [i.get("name") for i in imports if isinstance(i, dict)][:100],
            "functions": normalized,
            "function_count": len(normalized),
        }

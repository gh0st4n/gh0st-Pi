"""Local skill discovery, validation and simple task matching.

Skills are `SKILL.md` files with a `name`/`description` frontmatter, the same
format Pi loads from `~/.pi/agent/skills/`. This module validates the metadata
against Pi's limits, measures the context footprint and ranks local skills for
a task. It never downloads or installs an external skill.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from integrations.common import ConfigError, app_dir

MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024
MAX_RECOMMENDED_LINES = 150
CHARS_PER_TOKEN = 4
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
WORD_PATTERN = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "with", "by",
    "is", "are", "be", "this", "that", "it", "as", "at", "from", "use", "using",
    "yang", "dan", "untuk", "dengan", "di", "ke", "dari", "pada", "atau", "ini",
    "itu", "sebagai", "dalam", "adalah", "akan", "bisa", "bila", "jika", "agar",
})


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    path: Path
    body: str
    lines: int
    bytes: int

    @property
    def estimated_tokens(self) -> int:
        return max(1, self.bytes // CHARS_PER_TOKEN)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "path": str(self.path),
            "lines": self.lines,
            "bytes": self.bytes,
            "estimated_tokens": self.estimated_tokens,
        }


@dataclass(frozen=True)
class SkillIssue:
    level: str  # error | warning
    path: str
    message: str

    def to_dict(self) -> Dict[str, str]:
        return {"level": self.level, "path": self.path, "message": self.message}


def skills_dir(directory: Optional[Path] = None) -> Path:
    return Path(directory) if directory is not None else app_dir() / "skills"


def parse_frontmatter(text: str) -> Tuple[Dict[str, str], str]:
    """Read the small `key: value` frontmatter used by SKILL.md files."""
    normalized = text.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return {}, normalized
    end = normalized.find("\n---", 4)
    if end == -1:
        return {}, normalized
    header = normalized[4:end]
    body = normalized[end + 4:].lstrip("\n")
    values: Dict[str, str] = {}
    for line in header.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        key, _, raw = line.partition(":")
        value = raw.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values, body


def _validate_metadata(path: Path, meta: Dict[str, str], text: str) -> List[SkillIssue]:
    issues: List[SkillIssue] = []
    where = str(path)
    if not meta:
        issues.append(SkillIssue("error", where, "frontmatter name/description tidak ditemukan"))
        return issues
    name = meta.get("name", "").strip()
    description = meta.get("description", "").strip()
    if not name:
        issues.append(SkillIssue("error", where, "name wajib diisi"))
    else:
        if len(name) > MAX_NAME_LENGTH:
            issues.append(SkillIssue("error", where, f"name melebihi {MAX_NAME_LENGTH} karakter"))
        if not NAME_PATTERN.match(name):
            issues.append(SkillIssue(
                "error", where,
                "name hanya boleh huruf kecil, angka, dan satu tanda hubung",
            ))
    for line in text.replace("\r\n", "\n").split("\n---", 1)[0].splitlines()[1:]:
        key, sep, raw_value = line.partition(":")
        raw_value = raw_value.strip()
        if (sep and key.strip() in ("name", "description") and raw_value
                and raw_value[0] not in "\"'" and ": " in raw_value):
            issues.append(SkillIssue(
                "error", where,
                f"{key.strip()} mengandung ': ' tanpa tanda kutip; bungkus dengan \"...\"",
            ))
    if not description:
        issues.append(SkillIssue("error", where, "description wajib diisi"))
    elif len(description) > MAX_DESCRIPTION_LENGTH:
        issues.append(SkillIssue(
            "error", where, f"description melebihi {MAX_DESCRIPTION_LENGTH} karakter"
        ))
    lines = len(text.splitlines())
    if lines > MAX_RECOMMENDED_LINES:
        issues.append(SkillIssue(
            "warning", where,
            f"{lines} baris; disarankan <= {MAX_RECOMMENDED_LINES} baris untuk model lokal",
        ))
    return issues


def scan_skills(directory: Optional[Path] = None) -> Tuple[List[Skill], List[SkillIssue]]:
    """Return valid skills and every validation issue found."""
    base = skills_dir(directory)
    if not base.is_dir():
        return [], [SkillIssue("error", str(base), "direktori skills tidak ditemukan")]
    skills: List[Skill] = []
    issues: List[SkillIssue] = []
    seen: Dict[str, Path] = {}
    for path in sorted(base.glob("*/SKILL.md")):
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as exc:
            issues.append(SkillIssue("error", str(path), f"tidak bisa dibaca: {exc}"))
            continue
        meta, body = parse_frontmatter(raw)
        problems = _validate_metadata(path, meta, raw)
        issues.extend(problems)
        if any(issue.level == "error" for issue in problems):
            continue
        name = meta["name"].strip()
        if name in seen:
            issues.append(SkillIssue(
                "error", str(path), f"name duplikat '{name}' (sudah ada di {seen[name]})"
            ))
            continue
        seen[name] = path
        skills.append(Skill(
            name=name,
            description=meta["description"].strip(),
            path=path,
            body=body,
            lines=len(raw.splitlines()),
            bytes=len(raw.encode("utf-8")),
        ))
    return sorted(skills, key=lambda skill: skill.name), issues


def check_skills(directory: Optional[Path] = None) -> Dict[str, Any]:
    """Validate every skill and report its context footprint."""
    skills, issues = scan_skills(directory)
    return {
        "ok": not any(issue.level == "error" for issue in issues),
        "skills": [skill.to_dict() for skill in skills],
        "issues": [issue.to_dict() for issue in issues],
        "count": len(skills),
        "total_lines": sum(skill.lines for skill in skills),
        "total_bytes": sum(skill.bytes for skill in skills),
        "estimated_tokens": sum(skill.estimated_tokens for skill in skills),
    }


def _tokens(text: str) -> set:
    return {
        token for token in WORD_PATTERN.findall(text.lower())
        if token not in STOPWORDS
    }


def match_skills(
    task: str,
    skills: Optional[List[Skill]] = None,
    *,
    directory: Optional[Path] = None,
    limit: int = 3,
) -> List[Dict[str, Any]]:
    """Rank local skills for a task without loading any SKILL.md content."""
    if skills is None:
        skills, _ = scan_skills(directory)
    wanted = _tokens(task)
    if not wanted:
        return []
    ranked: List[Dict[str, Any]] = []
    for skill in skills:
        name_tokens = _tokens(skill.name)
        description_tokens = _tokens(skill.description)
        body_tokens = _tokens(skill.body)
        score = 0
        matched: List[str] = []
        for token in sorted(wanted):
            weight = 0
            if token in name_tokens:
                weight += 4
            if token in description_tokens:
                weight += 2
            if token in body_tokens:
                weight += 1
            if weight:
                score += weight
                matched.append(token)
        if score <= 0:
            continue
        ranked.append({
            "name": skill.name,
            "description": skill.description,
            "path": str(skill.path),
            "score": score,
            "matched": matched,
            "lines": skill.lines,
            "estimated_tokens": skill.estimated_tokens,
        })
    ranked.sort(key=lambda item: (-item["score"], item["name"]))
    return ranked[:max(1, int(limit))]


def load_skill_text(name: str, directory: Optional[Path] = None) -> str:
    """Return one SKILL.md body; the caller only loads the chosen skill."""
    skills, issues = scan_skills(directory)
    for skill in skills:
        if skill.name == name:
            return skill.path.read_text(encoding="utf-8")
    known = ", ".join(skill.name for skill in skills) or "(tidak ada)"
    detail = ""
    if issues:
        detail = f"; {len(issues)} issue ditemukan, jalankan: gh0st-ai skills check"
    raise ConfigError(f"Skill tidak dikenal: '{name}' (tersedia: {known}){detail}")


__all__ = [
    "MAX_DESCRIPTION_LENGTH",
    "MAX_NAME_LENGTH",
    "MAX_RECOMMENDED_LINES",
    "Skill",
    "SkillIssue",
    "check_skills",
    "load_skill_text",
    "match_skills",
    "parse_frontmatter",
    "scan_skills",
    "skills_dir",
]

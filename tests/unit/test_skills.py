"""Skill discovery, metadata validation and local matching tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from integrations.common import ConfigError
from integrations.skills import (
    check_skills,
    load_skill_text,
    match_skills,
    parse_frontmatter,
    scan_skills,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_SKILLS = {
    "bug-bounty-reporter",
    "code-review-security",
    "hard-coding-systems",
    "reverse-engineering",
    "soft-coding-automation",
    "web-security",
}


def _skill_text(name: str, description: str = "Contoh skill.", extra_lines: int = 2) -> str:
    body = "\n".join(f"Baris isi {index}." for index in range(extra_lines))
    return f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n\n{body}\n"


class SkillRepositoryTest(unittest.TestCase):
    def test_repository_skills_are_valid_and_small(self) -> None:
        report = check_skills(REPO_ROOT / "skills")
        self.assertTrue(report["ok"], report["issues"])
        self.assertEqual(report["issues"], [])
        self.assertEqual({item["name"] for item in report["skills"]}, EXPECTED_SKILLS)
        for item in report["skills"]:
            self.assertLessEqual(item["lines"], 150, item["name"])
            self.assertGreater(item["estimated_tokens"], 0)
        self.assertEqual(report["count"], 6)
        self.assertLess(report["total_lines"], 900)
        self.assertGreater(report["total_bytes"], 0)
        self.assertGreater(report["estimated_tokens"], 0)


class SkillValidationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _write(self, folder: str, content: str) -> None:
        directory = self.base / folder
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text(content, encoding="utf-8")

    def test_bad_metadata_is_reported(self) -> None:
        self._write("bad-name", _skill_text("Bad_Name"))
        self._write("missing-description", "---\nname: missing-description\n---\n\nisi\n")
        report = check_skills(self.base)
        self.assertFalse(report["ok"])
        messages = " ".join(issue["message"] for issue in report["issues"])
        self.assertIn("name hanya boleh", messages)
        self.assertIn("description wajib", messages)
        self.assertEqual(report["count"], 0)

    def test_unquoted_colon_in_description_is_rejected(self) -> None:
        self._write(
            "colon",
            "---\nname: colon-skill\ndescription: Panduan: sink berbahaya\n---\n\nisi\n",
        )
        report = check_skills(self.base)
        self.assertFalse(report["ok"])
        self.assertTrue(any("tanda kutip" in issue["message"] for issue in report["issues"]))

    def test_duplicate_skill_name_is_rejected(self) -> None:
        self._write("first", _skill_text("same-name"))
        self._write("second", _skill_text("same-name"))
        report = check_skills(self.base)
        self.assertFalse(report["ok"])
        self.assertTrue(any("duplikat" in issue["message"] for issue in report["issues"]))
        self.assertEqual(report["count"], 1)

    def test_long_skill_is_a_warning_not_an_error(self) -> None:
        self._write("long-skill", _skill_text("long-skill", extra_lines=160))
        report = check_skills(self.base)
        self.assertTrue(report["ok"])
        self.assertTrue(any(issue["level"] == "warning" for issue in report["issues"]))

    def test_frontmatter_parser_handles_colons_in_description(self) -> None:
        meta, body = parse_frontmatter(_skill_text("demo", "Review kode: sink berbahaya"))
        self.assertEqual(meta["name"], "demo")
        self.assertEqual(meta["description"], "Review kode: sink berbahaya")
        self.assertIn("# demo", body)


class SkillMatchingTest(unittest.TestCase):
    def test_match_selects_expected_skill(self) -> None:
        cases = {
            "buffer overflow di kode C perlu sanitizer": "hard-coding-systems",
            "laporan bug bounty XSS terverifikasi": "bug-bounty-reporter",
            "tulis skrip POSIX shell automation": "soft-coding-automation",
            "reverse engineering binary ELF": "reverse-engineering",
            "review keamanan dengan semgrep bandit": "code-review-security",
            "uji XSS dan SSRF pada API": "web-security",
        }
        for task, expected in cases.items():
            with self.subTest(task=task):
                matches = match_skills(task, directory=REPO_ROOT / "skills")
                self.assertTrue(matches, task)
                self.assertEqual(matches[0]["name"], expected)

    def test_no_match_returns_empty_list(self) -> None:
        matches = match_skills("resep kue cokelat", directory=REPO_ROOT / "skills")
        self.assertEqual(matches, [])

    def test_load_only_the_selected_skill(self) -> None:
        text = load_skill_text("web-security", directory=REPO_ROOT / "skills")
        self.assertIn("Web & API Security", text)
        self.assertNotIn("# Reverse Engineering", text)
        with self.assertRaises(ConfigError):
            load_skill_text("does-not-exist", directory=REPO_ROOT / "skills")

    def test_scan_returns_skill_objects(self) -> None:
        skills, issues = scan_skills(REPO_ROOT / "skills")
        self.assertEqual(issues, [])
        self.assertEqual(len(skills), 6)
        self.assertEqual(skills[0].path.name, "SKILL.md")


if __name__ == "__main__":
    unittest.main()

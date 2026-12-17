"""Documentation structure and local link tests."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REQUIRED_DOCS = (
    "docs/PROMPT.md",
    "docs/architecture/overview.md",
    "docs/architecture/components.md",
    "docs/architecture/data-flow.md",
    "docs/installation/requirements.md",
    "docs/installation/installation.md",
    "docs/configuration/models.md",
    "docs/configuration/providers.md",
    "docs/configuration/routing.md",
    "docs/configuration/mcp.md",
    "docs/configuration/skills.md",
    "docs/configuration/optimizations.md",
    "docs/integrations/pi.md",
    "docs/integrations/hexstrike.md",
    "docs/integrations/browser.md",
    "docs/integrations/omniroute.md",
    "docs/development/structure.md",
    "docs/development/contributing.md",
    "docs/development/coding-standards.md",
    "docs/testing/testing.md",
    "docs/testing/verification.md",
    "docs/troubleshooting/common-issues.md",
)
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)#]+)(?:#[^)]*)?\)")


class DocumentationTest(unittest.TestCase):
    def test_required_docs_exist_and_are_not_empty(self) -> None:
        for relative in REQUIRED_DOCS:
            with self.subTest(doc=relative):
                path = REPO_ROOT / relative
                self.assertTrue(path.is_file(), relative)
                self.assertGreater(len(path.read_text(encoding="utf-8").strip()), 100)

    def test_all_local_markdown_links_resolve(self) -> None:
        markdown_files = [REPO_ROOT / "README.md", *sorted((REPO_ROOT / "docs").rglob("*.md"))]
        missing: list[str] = []
        for path in markdown_files:
            text = path.read_text(encoding="utf-8")
            for match in LINK_RE.finditer(text):
                target = match.group(1).strip()
                if not target or target.startswith(("http://", "https://", "mailto:", "`")):
                    continue
                resolved = (path.parent / target).resolve()
                if not resolved.exists():
                    missing.append(f"{path.relative_to(REPO_ROOT)} -> {target}")
        self.assertEqual(missing, [])

    def test_skill_docs_list_every_skill_directory(self) -> None:
        skills_doc = (REPO_ROOT / "docs/configuration/skills.md").read_text(encoding="utf-8")
        for skill_dir in sorted((REPO_ROOT / "skills").iterdir()):
            if skill_dir.is_dir():
                self.assertIn(f"`{skill_dir.name}`", skills_doc)

    def test_commands_documented_in_readme_and_testing_docs_exist(self) -> None:
        testing_doc = (REPO_ROOT / "docs/testing/testing.md").read_text(encoding="utf-8")
        for name in (
            "test_installer.py",
            "test_skills.py",
            "test_docs.py",
            "test_routing_config.py",
            "test_task_router.py",
        ):
            self.assertIn(name, testing_doc)
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("gh0st-ai skills", (REPO_ROOT / "docs/configuration/skills.md").read_text(encoding="utf-8"))
        self.assertIn("docs/configuration/skills.md", readme)

    def test_scripts_have_no_crlf(self) -> None:
        scripts = [REPO_ROOT / "setup.sh", REPO_ROOT / "uninstall.sh", REPO_ROOT / "bin/gh0st-ai"]
        for script in scripts:
            with self.subTest(script=script.name):
                self.assertNotIn(b"\r\n", script.read_bytes())


if __name__ == "__main__":
    unittest.main()

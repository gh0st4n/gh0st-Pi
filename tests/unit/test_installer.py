"""Shell syntax checks and one-line installer bootstrap tests."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REQUIRED_MODULES = (
    "common config preflight gpu deps llama models env uv service helpers pi hexstrike finalize"
).split()


def _tool_available(name: str) -> bool:
    return shutil.which(name) is not None


class ShellSyntaxTest(unittest.TestCase):
    def test_all_shell_scripts_pass_sh_n(self) -> None:
        if not _tool_available("sh"):
            self.skipTest("sh tidak tersedia")
        scripts = [
            REPO_ROOT / "setup.sh",
            REPO_ROOT / "uninstall.sh",
            *sorted((REPO_ROOT / "src").glob("*.sh")),
            REPO_ROOT / "bin" / "gh0st-ai",
            REPO_ROOT / "bin" / "gh0st-hexstrike",
        ]
        for script in scripts:
            with self.subTest(script=script.name):
                proc = subprocess.run(
                    ["sh", "-n", str(script)],
                    capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_setup_has_no_crlf(self) -> None:
        data = (REPO_ROOT / "setup.sh").read_bytes()
        self.assertNotIn(b"\r\n", data)

    def test_setup_help_without_root(self) -> None:
        if not _tool_available("sh"):
            self.skipTest("sh tidak tersedia")
        proc = subprocess.run(
            ["sh", str(REPO_ROOT / "setup.sh"), "--help"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Usage: sudo sh setup.sh", proc.stdout)
        self.assertIn("gpu-check", proc.stdout)

    def test_setup_rejects_unknown_option(self) -> None:
        if not _tool_available("sh"):
            self.skipTest("sh tidak tersedia")
        proc = subprocess.run(
            ["sh", str(REPO_ROOT / "setup.sh"), "--opsi-palsu"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Opsi tidak dikenal", proc.stderr)

    def test_uninstall_help_without_root(self) -> None:
        if not _tool_available("sh"):
            self.skipTest("sh tidak tersedia")
        proc = subprocess.run(
            ["sh", str(REPO_ROOT / "uninstall.sh"), "--help"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--dry-run", proc.stdout)


class BootstrapTest(unittest.TestCase):
    """Test setup.sh one-line bootstrap with a local archive and fake sudo."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.marker = self.root / "marker.txt"
        self.archive = self.root / "repo.tar.gz"
        self._make_archive(include_modules=True)

        self.workdir = self.root / "work"
        self.workdir.mkdir()
        self.setup_copy = self.workdir / "setup.sh"
        shutil.copy2(REPO_ROOT / "setup.sh", self.setup_copy)
        self.setup_copy.chmod(0o755)

        self.fakebin = self.root / "fakebin"
        self.fakebin.mkdir()
        if _tool_available("sudo"):
            fake_sudo = self.fakebin / "sudo"
            fake_sudo.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" >> \"$FAKE_SUDO_LOG\"\n"
                "exec \"$@\"\n",
                encoding="utf-8",
            )
            fake_sudo.chmod(0o755)

    def _make_archive(self, *, include_modules: bool = True) -> None:
        tree = self.root / "archive-src" / "gh0st-Pi-main"
        if tree.exists():
            shutil.rmtree(tree.parent)
        tree.mkdir(parents=True)
        (tree / "setup.sh").write_text(
            "#!/bin/sh\n"
            "printf 'ran:%s:%s\\n' \"${GH0ST_REF:-}\" \"$*\" >> \"$MARKER_FILE\"\n"
            "exit 0\n",
            encoding="utf-8",
        )
        (tree / "setup.sh").chmod(0o755)
        (tree / "src").mkdir()
        modules = REQUIRED_MODULES if include_modules else REQUIRED_MODULES[:-1]
        for module in modules:
            (tree / "src" / f"{module}.sh").write_text("# stub\n", encoding="utf-8")
        (tree / "config" / "routing").mkdir(parents=True)
        (tree / "config" / "routing" / "routing.yaml").write_text("routing: {}\n", encoding="utf-8")
        with tarfile.open(self.archive, "w:gz") as tar:
            tar.add(tree, arcname="gh0st-Pi-main")

    def _run_bootstrap(self, args: list) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env.update({
            "GH0ST_SOURCE_URL": self.archive.as_uri(),
            "MARKER_FILE": str(self.marker),
            "FAKE_SUDO_LOG": str(self.root / "sudo.log"),
            "PATH": f"{self.fakebin}:{env.get('PATH', '')}",
        })
        return subprocess.run(
            ["sh", str(self.setup_copy), *args],
            capture_output=True, text=True, timeout=60, env=env,
        )

    def test_bootstrap_extracts_and_runs_archive_setup(self) -> None:
        if not (_tool_available("curl") or _tool_available("wget")):
            self.skipTest("curl/wget tidak tersedia")
        proc = self._run_bootstrap(["--ref", "v9.9.9"])
        output = proc.stdout + proc.stderr
        self.assertIn("mengunduh sumber", output)
        if proc.returncode != 0 and "instalasi butuh akses root" in output:
            self.skipTest("sudo/doas tidak tersedia untuk uji non-root")
        self.assertEqual(proc.returncode, 0, output)
        self.assertTrue(self.marker.is_file(), output)
        marker = self.marker.read_text(encoding="utf-8")
        self.assertIn("ran:v9.9.9:", marker)

    def test_piped_setup_uses_bootstrap(self) -> None:
        """One-line style: script comes from stdin so $0 is 'sh', not setup.sh."""
        if not (_tool_available("curl") or _tool_available("wget")):
            self.skipTest("curl/wget tidak tersedia")
        env = os.environ.copy()
        env.update({
            "GH0ST_SOURCE_URL": self.archive.as_uri(),
            "MARKER_FILE": str(self.marker),
            "FAKE_SUDO_LOG": str(self.root / "sudo.log"),
            "PATH": f"{self.fakebin}:{env.get('PATH', '')}",
        })
        script = self.setup_copy.read_text(encoding="utf-8")
        proc = subprocess.run(["sh"], input=script, cwd=str(self.workdir), env=env,
                              capture_output=True, text=True, timeout=60)
        output = proc.stdout + proc.stderr
        self.assertIn("mengunduh sumber", output)
        if proc.returncode != 0 and "instalasi butuh akses root" in output:
            self.skipTest("sudo/doas tidak tersedia untuk uji non-root")
        self.assertEqual(proc.returncode, 0, output)
        self.assertTrue(self.marker.exists(), output)

    def test_checksum_mismatch_stops_before_execution(self) -> None:
        if not (_tool_available("curl") or _tool_available("wget")):
            self.skipTest("curl/wget tidak tersedia")
        env = os.environ.copy()
        env.update({
            "GH0ST_SOURCE_URL": self.archive.as_uri(),
            "GH0ST_TARBALL_SHA256": "0" * 64,
            "MARKER_FILE": str(self.marker),
            "FAKE_SUDO_LOG": str(self.root / "sudo.log"),
            "PATH": f"{self.fakebin}:{env.get('PATH', '')}",
        })
        proc = subprocess.run(["sh", str(self.setup_copy)], env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("SHA256 tidak cocok", proc.stderr)
        self.assertFalse(self.marker.exists())

    def test_checksum_match_is_accepted(self) -> None:
        if not (_tool_available("curl") or _tool_available("wget")):
            self.skipTest("curl/wget tidak tersedia")
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        env = os.environ.copy()
        env.update({
            "GH0ST_SOURCE_URL": self.archive.as_uri(),
            "GH0ST_TARBALL_SHA256": digest,
            "MARKER_FILE": str(self.marker),
            "FAKE_SUDO_LOG": str(self.root / "sudo.log"),
            "PATH": f"{self.fakebin}:{env.get('PATH', '')}",
        })
        proc = subprocess.run(["sh", str(self.setup_copy)], env=env,
                              capture_output=True, text=True, timeout=60)
        output = proc.stdout + proc.stderr
        if proc.returncode != 0 and "instalasi butuh akses root" in output:
            self.skipTest("sudo/doas tidak tersedia")
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("checksum SHA256 cocok", output)
        self.assertTrue(self.marker.exists())

    def test_missing_module_in_archive_is_rejected(self) -> None:
        self._make_archive(include_modules=False)
        if not (_tool_available("curl") or _tool_available("wget")):
            self.skipTest("curl/wget tidak tersedia")
        env = os.environ.copy()
        env.update({
            "GH0ST_SOURCE_URL": self.archive.as_uri(),
            "MARKER_FILE": str(self.marker),
            "FAKE_SUDO_LOG": str(self.root / "sudo.log"),
            "PATH": f"{self.fakebin}:{env.get('PATH', '')}",
        })
        proc = subprocess.run(["sh", str(self.setup_copy)], env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("modul wajib hilang", proc.stderr)
        self.assertFalse(self.marker.exists())

    def test_is_not_root_or_permission_error_message(self) -> None:
        # Bootstrap without curl/wget in PATH must produce a clear error.
        if os.geteuid() == 0:
            self.skipTest("uji non-root dilewati saat root")
        minimal = self.root / "minimalbin"
        minimal.mkdir()
        for tool in ("sh", "mktemp", "rm", "tar", "dirname", "id", "env", "sha256sum", "cut", "printf"):
            found = shutil.which(tool)
            if found:
                (minimal / tool).symlink_to(found)
        env = {"PATH": str(minimal), "HOME": str(self.root),
               "GH0ST_SOURCE_URL": self.archive.as_uri(),
               "MARKER_FILE": str(self.marker)}
        proc = subprocess.run(["/bin/sh", str(self.setup_copy)], env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("curl dan wget tidak ditemukan", proc.stderr)
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main()

"""MCP registry and controller tests (no real Pi or server required)."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from integrations.mcp import MCPController, MCPRegistry, MCPRegistryError, load_registry
from tests.support import FakeProvider

REPO_ROOT = Path(__file__).resolve().parents[2]


class MCPRegistryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.paths = {
            "GH0ST_ROOT": "/opt/gh0st-pi",
            "GH0ST_STATE": "/opt/gh0st-pi/state",
            "HEX_DIR": "/opt/gh0st-pi/tools/hexstrike-ai",
            "HEX_ENV": "/opt/gh0st-pi/tools/hexstrike-ai/hexstrike-env",
            "HEX_PORT": "8888",
            "BIN_DIR": "/usr/local/bin",
            "HOME": str(self.base / "home"),
        }

    def _registry(self) -> MCPRegistry:
        return load_registry(
            directory=REPO_ROOT / "config",
            state_path=self.base / "mcp-state.json",
            paths=self.paths,
        )

    def test_repository_registry_expands_paths_and_is_lazy(self) -> None:
        registry = self._registry()
        self.assertIn("hexstrike", registry.servers)
        hexstrike = registry.servers["hexstrike"]
        self.assertTrue(hexstrike.enabled)
        self.assertTrue(hexstrike.lazy)
        self.assertEqual(hexstrike.pi_command,
                         "/opt/gh0st-pi/tools/hexstrike-ai/hexstrike-env/bin/python")
        self.assertIn("/opt/gh0st-pi/tools/hexstrike-ai/hexstrike_mcp_modular.py",
                      hexstrike.pi["args"])
        self.assertIn("http://127.0.0.1:8888", hexstrike.pi["args"])
        self.assertFalse(registry.servers["ghidra"].enabled)
        self.assertEqual([s.name for s in registry.enabled_servers()], ["hexstrike"])

    def test_enable_disable_persists_override(self) -> None:
        registry = self._registry()
        registry.set_enabled("ghidra", True)
        self.assertTrue(registry.servers["ghidra"].enabled)
        registry_again = self._registry()
        self.assertTrue(registry_again.servers["ghidra"].enabled)
        self.assertEqual(registry_again.managed(), [])
        registry_again.set_enabled("hexstrike", False)
        registry_third = self._registry()
        self.assertFalse(registry_third.servers["hexstrike"].enabled)
        self.assertIn("ghidra", [s.name for s in registry_third.enabled_servers()])
        mode = stat.S_IMODE((self.base / "mcp-state.json").stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_invalid_keys_and_values_are_rejected(self) -> None:
        cases = (
            "servers:\n  x:\n    enabled: true\n    kind: stdio\n    typo: 1\n",
            "servers:\n  x:\n    enabled: true\n    kind: stdio\n    pi:\n"
            "      command: x\n      bogus: 1\n",
            "servers:\n  x:\n    enabled: true\n    kind: stdio\n    pi:\n"
            "      url: ftp://example.com/mcp\n",
            "servers:\n  x:\n    enabled: true\n    kind: stdio\n    pi:\n"
            "      command: x\n      exposure: obvious\n",
            "servers:\n  x:\n    enabled: true\n    kind: stdio\n    service:\n"
            "      command: [\"/bin/true\"]\n      health_url: \"not-a-url\"\n",
        )
        for index, body in enumerate(cases):
            directory = self.base / f"bad-config-{index}"
            (directory / "mcp").mkdir(parents=True)
            (directory / "mcp" / "servers.yaml").write_text(body, encoding="utf-8")
            with self.subTest(case=index):
                with self.assertRaises(MCPRegistryError):
                    load_registry(
                        directory=directory,
                        state_path=self.base / f"bad-state-{index}.json",
                        paths=self.paths,
                    )

    def test_unknown_server_raises_clear_error(self) -> None:
        registry = self._registry()
        with self.assertRaises(MCPRegistryError):
            registry.set_enabled("does-not-exist", True)

    def test_invalid_registry_file_is_rejected(self) -> None:
        config_dir = self.base / "config"
        (config_dir / "mcp").mkdir(parents=True)
        (config_dir / "mcp" / "servers.yaml").write_text("servers: {}\n", encoding="utf-8")
        with self.assertRaises(MCPRegistryError):
            load_registry(directory=config_dir, state_path=self.base / "state.json",
                          paths=self.paths)


class MCPControllerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.home = self.base / "home"
        self.home.mkdir()
        self.log = self.base / "pi.log"
        self.fake_pi = self.base / "pi"
        self.fake_pi.write_text(
            "#!/bin/sh\n"
            "printf '%s\\n' \"$*\" >> \"$FAKE_PI_LOG\"\n"
            "printf 'ok\\n'\n"
            "exit 0\n",
            encoding="utf-8",
        )
        self.fake_pi.chmod(0o755)
        os.environ["FAKE_PI_LOG"] = str(self.log)
        self.addCleanup(os.environ.pop, "FAKE_PI_LOG", None)

        self.paths = {
            "GH0ST_ROOT": str(self.base / "root"),
            "GH0ST_STATE": str(self.base / "state"),
            "HEX_DIR": str(self.base / "hex"),
            "HEX_ENV": str(self.base / "hex" / "env"),
            "HEX_PORT": "8888",
            "BIN_DIR": str(self.base / "bin"),
            "HOME": str(self.home),
        }
        self.config_dir = self.base / "config"
        (self.config_dir / "mcp").mkdir(parents=True)
        self.state_file = self.base / "mcp-state.json"

    def _write_registry(self, command: str, service_command: str | None = None,
                        health_url: str | None = None,
                        start_timeout: int | None = None) -> None:
        service_yaml = ""
        if service_command:
            import json
            command_list = json.dumps(service_command.split())
            service_yaml = (
                "    service:\n"
                f"      command: {command_list}\n"
                f"      pid_file: \"{self.paths['GH0ST_STATE']}/mcp/hex.pid\"\n"
                f"      log_file: \"{self.paths['GH0ST_STATE']}/mcp/hex.log\"\n"
            )
            if health_url:
                service_yaml += f"      health_url: \"{health_url}\"\n"
            if start_timeout is not None:
                service_yaml += f"      start_timeout: {start_timeout}\n"
        (self.config_dir / "mcp" / "servers.yaml").write_text(
            "version: 1\n"
            "servers:\n"
            "  hex:\n"
            "    enabled: true\n"
            "    lazy: true\n"
            "    kind: stdio\n"
            "    description: \"Fake server\"\n"
            "    pi:\n"
            f"      command: \"{command}\"\n"
            "      args: []\n"
            "      exposure: deferred\n"
            f"{service_yaml}"
            "  disabled-one:\n"
            "    enabled: false\n"
            "    kind: note\n"
            "    description: \"Disabled\"\n"
            "  note-only:\n"
            "    enabled: false\n"
            "    kind: note\n"
            "    description: \"Only a note\"\n",
            encoding="utf-8",
        )

    def _controller(self, pi_bin: str | None = None) -> MCPController:
        registry = load_registry(
            directory=self.config_dir,
            state_path=self.state_file,
            paths=self.paths,
        )
        return MCPController(
            registry,
            paths=self.paths,
            pi_bin=pi_bin if pi_bin is not None else str(self.fake_pi),
            sleep=lambda _: None,
        )

    def test_sync_pi_adds_enabled_server_and_preserves_skipped(self) -> None:
        fake_python = self.base / "python-fake"
        fake_python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_python.chmod(0o755)
        self._write_registry(str(fake_python))
        controller = self._controller()
        result = controller.sync_pi()
        self.assertTrue(result["ok"])
        self.assertTrue(result["synced"])
        self.assertEqual(result["added"], ["hex"])
        calls = self.log.read_text(encoding="utf-8")
        self.assertIn("mcp add hex", calls)
        self.assertIn("--exposure deferred", calls)
        self.assertIn(str(fake_python), calls)

        controller.registry.set_enabled("hex", False)
        result = controller.sync_pi()
        self.assertTrue(result["ok"])
        self.assertEqual(result["removed"], ["hex"])
        calls = self.log.read_text(encoding="utf-8")
        self.assertIn("mcp remove hex", calls)

    def test_sync_pi_skips_missing_command(self) -> None:
        self._write_registry("/nonexistent/python")
        controller = self._controller()
        result = controller.sync_pi()
        self.assertTrue(result["ok"])
        self.assertEqual(result["added"], [])
        self.assertEqual(result["skipped"][0]["name"], "hex")
        self.assertFalse(self.log.exists())

    def test_enable_note_server_is_rejected(self) -> None:
        self._write_registry("/bin/true")
        controller = self._controller()
        with self.assertRaises(MCPRegistryError):
            controller.enable("note-only")
        self.assertFalse(controller.registry.servers["note-only"].enabled)

    def test_sync_failed_add_keeps_previous_managed(self) -> None:
        fake_python = self.base / "python-fake"
        fake_python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_python.chmod(0o755)
        self._write_registry(str(fake_python))
        controller = self._controller()
        controller.registry.set_managed(["hex"])

        class Failed:
            returncode = 1
            stdout = ""
            stderr = "boom"

        controller._run_pi = lambda pi_bin, args: Failed()
        result = controller.sync_pi()
        self.assertEqual(result["failed"], ["hex"])
        self.assertIn("hex", controller.registry.managed())

    def test_start_health_timeout_stops_process_and_clears_pid(self) -> None:
        self._write_registry("/bin/true", service_command="/bin/sleep 30",
                             health_url="http://127.0.0.1:9/health", start_timeout=1)
        controller = self._controller()
        result = controller.start("hex")
        self.assertFalse(result["started"])
        self.assertIn("Health check", result["error"])
        self.assertIsInstance(result.get("pid"), int)
        self.assertFalse(controller._pid_alive(result["pid"]))
        pid_file = Path(self.paths["GH0ST_STATE"]) / "mcp" / "hex.pid"
        self.assertFalse(pid_file.exists())

    def test_sync_pi_without_pi_reports_not_synced(self) -> None:
        fake_python = self.base / "python-fake"
        fake_python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_python.chmod(0o755)
        self._write_registry(str(fake_python))
        controller = self._controller(pi_bin="/nonexistent/pi")
        result = controller.sync_pi()
        self.assertFalse(result["synced"])
        self.assertIn("pi", result["message"].lower())

    def test_service_lifecycle_start_status_stop(self) -> None:
        self._write_registry("/bin/sleep", service_command="/bin/sleep 30")
        controller = self._controller()
        start = controller.start("hex")
        self.assertTrue(start["started"], start)
        pid = start["pid"]
        self.assertIsInstance(pid, int)
        self.addCleanup(controller.stop, "hex")
        rows = {row["name"]: row for row in controller.status()}
        self.assertTrue(rows["hex"]["process"]["running"])
        stop = controller.stop("hex")
        self.assertTrue(stop["stopped"])
        rows = {row["name"]: row for row in controller.status()}
        self.assertFalse(rows["hex"]["process"]["running"])
        self.assertFalse(controller._pid_alive(pid))

    def test_test_command_checks_missing_command(self) -> None:
        self._write_registry("/nonexistent/python")
        controller = self._controller()
        result = controller.test("hex")
        self.assertFalse(result["ok"])
        self.assertEqual(result["checks"][0]["name"], "pi_command")

    def test_test_health_check_uses_http(self) -> None:
        fake_python = self.base / "python-fake"
        fake_python.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_python.chmod(0o755)
        provider = FakeProvider(["x"])
        self.addCleanup(provider.close)
        # The fake provider returns 404 on /health; point health_url at /models instead.
        service_yaml = (
            "    service:\n"
            "      command: [\"/bin/true\"]\n"
            f"      health_url: \"{provider.url}/models\"\n"
            "      pid_file: \"\"\n"
            "      log_file: \"\"\n"
        )
        (self.config_dir / "mcp" / "servers.yaml").write_text(
            "version: 1\nservers:\n  hex:\n    enabled: true\n    kind: stdio\n"
            "    description: Fake\n    pi:\n"
            f"      command: \"{fake_python}\"\n      args: []\n"
            f"{service_yaml}",
            encoding="utf-8",
        )
        controller = self._controller()
        result = controller.test("hex")
        self.assertTrue(result["ok"], result)
        names = [check["name"] for check in result["checks"]]
        self.assertIn("health", names)


if __name__ == "__main__":
    unittest.main()

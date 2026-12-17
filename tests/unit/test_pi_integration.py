"""Pi router provider configuration tests."""

from __future__ import annotations

import json
import stat
import tempfile
import unittest
from pathlib import Path

from integrations.common import ConfigError
from integrations.pi_integration import (
    ROUTER_PROVIDER_ID,
    build_router_models,
    remove_pi_router,
    sync_pi_router,
)
from integrations.routing import load_routing_config
from tests.support import write_config

REPO_ROOT = Path(__file__).resolve().parents[2]


class PiIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.agent = self.base / "agent"
        write_config(self.base / "cfg")
        self.config = load_routing_config(self.base / "cfg")

    def test_repository_models_include_auto_local_cloud(self) -> None:
        config = load_routing_config(REPO_ROOT / "config")
        ids = [m["id"] for m in build_router_models(config)]
        self.assertEqual(ids, ["gh0st-auto", "gh0st-local", "gh0st-cloud"])
        local_only_ids = [m["id"] for m in build_router_models(config, cloud_enabled=False)]
        self.assertEqual(local_only_ids, ["gh0st-auto", "gh0st-local"])

    def test_sync_preserves_user_providers_and_sets_default(self) -> None:
        self.agent.mkdir(parents=True)
        (self.agent / "models.json").write_text(json.dumps({
            "providers": {
                "user-provider": {
                    "baseUrl": "http://127.0.0.1:1/v1",
                    "api": "openai-completions",
                    "models": [{"id": "user-model"}],
                }
            }
        }), encoding="utf-8")
        (self.agent / "settings.json").write_text(json.dumps({
            "packages": ["npm:pi-llama-cpp@0.17.0"],
            "defaultProvider": "openai",
            "defaultModel": "gpt-test",
        }), encoding="utf-8")

        result = sync_pi_router("http://127.0.0.1:8090/v1", self.config, agent_dir=self.agent)
        self.assertEqual(result["provider"], ROUTER_PROVIDER_ID)
        self.assertEqual(result["default"], "gh0st-router/gh0st-auto")
        self.assertEqual(result["previous_default"],
                         {"provider": "openai", "model": "gpt-test"})

        models = json.loads((self.agent / "models.json").read_text(encoding="utf-8"))
        self.assertIn("user-provider", models["providers"])
        provider = models["providers"][ROUTER_PROVIDER_ID]
        self.assertEqual(provider["baseUrl"], "http://127.0.0.1:8090/v1")
        self.assertEqual(provider["api"], "openai-completions")
        self.assertEqual([m["id"] for m in provider["models"]],
                         ["gh0st-auto", "gh0st-local", "gh0st-cloud"])
        self.assertTrue(all("contextWindow" in m for m in provider["models"]))

        settings = json.loads((self.agent / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["packages"], ["npm:pi-llama-cpp@0.17.0"])
        self.assertEqual(settings["defaultProvider"], ROUTER_PROVIDER_ID)
        self.assertEqual(settings["defaultModel"], "gh0st-auto")
        self.assertEqual(stat.S_IMODE((self.agent / "models.json").stat().st_mode), 0o600)

    def test_sync_keep_default_preserves_existing_default(self) -> None:
        self.agent.mkdir(parents=True)
        (self.agent / "settings.json").write_text(json.dumps({
            "defaultProvider": "openai",
            "defaultModel": "gpt-test",
        }), encoding="utf-8")
        result = sync_pi_router("http://127.0.0.1:8090/v1", self.config,
                                agent_dir=self.agent, set_default=False)
        self.assertFalse(result["default_set"])
        settings = json.loads((self.agent / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["defaultProvider"], "openai")
        self.assertEqual(settings["defaultModel"], "gpt-test")

    def test_cloud_disabled_omits_cloud_virtual_model(self) -> None:
        write_config(self.base / "cfg2", cloud_enabled=False)
        config = load_routing_config(self.base / "cfg2")
        ids = [m["id"] for m in build_router_models(config)]
        self.assertNotIn("gh0st-cloud", ids)

    def test_remove_only_removes_managed_entries(self) -> None:
        self.agent.mkdir(parents=True)
        (self.agent / "models.json").write_text(json.dumps({
            "providers": {"user-provider": {"baseUrl": "http://127.0.0.1:1/v1"}}
        }), encoding="utf-8")
        (self.agent / "settings.json").write_text(json.dumps({
            "defaultProvider": "openai",
            "defaultModel": "gpt-test",
            "enabledModels": ["gh0st-router/*", "openai/*"],
            "modelThinkingLevels": {"gh0st-router/gh0st-auto": "low", "openai/gpt": "high"},
        }), encoding="utf-8")
        sync_pi_router("http://127.0.0.1:8090/v1", self.config, agent_dir=self.agent)
        settings = json.loads((self.agent / "settings.json").read_text(encoding="utf-8"))
        settings["enabledModels"] = ["gh0st-router/*", "openai/*"]
        settings["modelThinkingLevels"] = {"gh0st-router/gh0st-auto": "low", "openai/gpt": "high"}
        (self.agent / "settings.json").write_text(json.dumps(settings), encoding="utf-8")

        result = remove_pi_router(agent_dir=self.agent)
        self.assertTrue(result["provider_removed"])
        self.assertTrue(result["default_cleared"])
        models = json.loads((self.agent / "models.json").read_text(encoding="utf-8"))
        self.assertNotIn(ROUTER_PROVIDER_ID, models["providers"])
        self.assertIn("user-provider", models["providers"])
        settings = json.loads((self.agent / "settings.json").read_text(encoding="utf-8"))
        self.assertNotIn("defaultProvider", settings)
        self.assertNotIn("defaultModel", settings)
        self.assertEqual(settings["enabledModels"], ["openai/*"])
        self.assertEqual(settings["modelThinkingLevels"], {"openai/gpt": "high"})

    def test_remove_keeps_user_default_when_not_ours(self) -> None:
        self.agent.mkdir(parents=True)
        (self.agent / "models.json").write_text(json.dumps({
            "providers": {ROUTER_PROVIDER_ID: {"baseUrl": "http://127.0.0.1:8090/v1"}}
        }), encoding="utf-8")
        (self.agent / "settings.json").write_text(json.dumps({
            "defaultProvider": "openai",
            "defaultModel": "gpt-test",
        }), encoding="utf-8")
        result = remove_pi_router(agent_dir=self.agent)
        self.assertTrue(result["provider_removed"])
        self.assertFalse(result["default_cleared"])
        settings = json.loads((self.agent / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["defaultProvider"], "openai")

    def test_invalid_json_is_not_overwritten(self) -> None:
        self.agent.mkdir(parents=True)
        bad = self.agent / "models.json"
        bad.write_text("{broken", encoding="utf-8")
        with self.assertRaises(ConfigError):
            sync_pi_router("http://127.0.0.1:8090/v1", self.config, agent_dir=self.agent)
        self.assertEqual(bad.read_text(encoding="utf-8"), "{broken")


if __name__ == "__main__":
    unittest.main()

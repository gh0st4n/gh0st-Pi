"""Routing policy and model registry validation tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from integrations.common import ConfigError
from integrations.routing import load_routing_config
from tests.support import write_config

REPO_ROOT = Path(__file__).resolve().parents[2]


class RoutingConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_repository_config_is_valid_and_local_first(self) -> None:
        config = load_routing_config(REPO_ROOT / "config")
        self.assertEqual(config.routing["strategy"], "automatic")
        self.assertEqual(config.routing["priority"], "local")
        self.assertEqual(config.routing["fallback"]["policy"], "same-tier")
        self.assertTrue(config.tier("local")["enabled"])
        self.assertTrue(config.tier("cloud")["enabled"])
        self.assertEqual(config.tier("local")["transport"], "direct")
        self.assertIn("Qwen3-4B-Q4_K_M.gguf", [m.id for m in config.models])
        self.assertTrue(any(m.default for m in config.models))
        self.assertTrue(config.cloud_models)

    def test_cross_tier_fallback_is_rejected(self) -> None:
        write_config(self.base, fallback_policy="cross-tier")
        with self.assertRaises(ConfigError):
            load_routing_config(self.base)

    def test_all_required_categories_exist(self) -> None:
        config = load_routing_config(REPO_ROOT / "config")
        required = {
            "general_chat", "hard_coding", "soft_coding", "code_review",
            "debugging", "reverse_engineering", "vulnerability_research",
            "web_security", "api_security", "reconnaissance",
            "browser_automation", "long_context_analysis",
        }
        self.assertTrue(required.issubset(set(config.categories)),
                        required - set(config.categories))

    def test_remote_omniroute_endpoint_is_rejected_by_default(self) -> None:
        write_config(
            self.base,
            local_transport="omniroute",
            local_providers=[{
                "name": "remote-gateway",
                "endpoint": "http://10.0.0.5:20128/v1",
                "model": "local-default",
            }],
        )
        os.environ.pop("GH0ST_ALLOW_REMOTE_GATEWAY", None)
        with self.assertRaises(ConfigError) as ctx:
            load_routing_config(self.base)
        self.assertIn("localhost", str(ctx.exception))

    def test_remote_omniroute_endpoint_requires_explicit_opt_in(self) -> None:
        write_config(
            self.base,
            local_transport="omniroute",
            local_providers=[{
                "name": "remote-gateway",
                "endpoint": "http://10.0.0.5:20128/v1",
                "model": "local-default",
            }],
        )
        os.environ["GH0ST_ALLOW_REMOTE_GATEWAY"] = "1"
        self.addCleanup(os.environ.pop, "GH0ST_ALLOW_REMOTE_GATEWAY", None)
        config = load_routing_config(self.base)
        self.assertEqual(config.providers["local"]["omniroute"][0].endpoint,
                         "http://10.0.0.5:20128/v1")

    def test_invalid_local_only_category_is_rejected(self) -> None:
        write_config(self.base, local_only_categories=["not-a-category"])
        with self.assertRaises(ConfigError):
            load_routing_config(self.base)

    def test_transport_must_exist_in_providers(self) -> None:
        import yaml

        write_config(self.base)
        path = self.base / "routing" / "routing.yaml"
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        doc["routing"]["tiers"]["local"]["transport"] = "missing-transport"
        path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        with self.assertRaises(ConfigError):
            load_routing_config(self.base)

    def test_duplicate_model_id_is_rejected(self) -> None:
        write_config(self.base, local_models=[
            {"id": "same.gguf", "default": True},
            {"id": "same.gguf"},
        ])
        with self.assertRaises(ConfigError):
            load_routing_config(self.base)

    def test_multiple_default_models_are_rejected(self) -> None:
        write_config(self.base, local_models=[
            {"id": "a.gguf", "default": True},
            {"id": "b.gguf", "default": True},
        ])
        with self.assertRaises(ConfigError):
            load_routing_config(self.base)

    def test_unknown_preferred_for_is_rejected(self) -> None:
        write_config(self.base, local_models=[
            {"id": "a.gguf", "default": True, "preferred_for": ["not-a-category"]},
        ])
        with self.assertRaises(ConfigError):
            load_routing_config(self.base)

    def test_empty_local_model_registry_is_rejected(self) -> None:
        write_config(self.base, local_models=[])
        with self.assertRaises(ConfigError):
            load_routing_config(self.base)

    def test_cli_config_validate_accepts_repository_config(self) -> None:
        import contextlib
        import io

        from integrations.cli.main import main

        os.environ["GH0ST_CONFIG_DIR"] = str(REPO_ROOT / "config")
        os.environ["HOME"] = str(self.base / "home")
        os.environ["GH0ST_MCP_STATE_FILE"] = str(self.base / "mcp-state.json")
        self.addCleanup(os.environ.pop, "GH0ST_CONFIG_DIR", None)
        self.addCleanup(os.environ.pop, "GH0ST_MCP_STATE_FILE", None)
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = main(["config", "validate"])
        self.assertEqual(code, 0, output.getvalue())
        self.assertIn("model registry : OK", output.getvalue())

    def test_endpoint_env_expansion(self) -> None:
        write_config(self.base, local_providers=[{
            "name": "local-env",
            "endpoint": "${GH0ST_TEST_LOCAL_ENDPOINT:-http://127.0.0.1:9999/v1}",
            "model": "auto",
        }])
        os.environ["GH0ST_TEST_LOCAL_ENDPOINT"] = "http://127.0.0.1:7777/v1"
        self.addCleanup(os.environ.pop, "GH0ST_TEST_LOCAL_ENDPOINT", None)
        config = load_routing_config(self.base)
        provider = config.providers["local"]["direct"][0]
        self.assertEqual(provider.endpoint, "http://127.0.0.1:7777/v1")


if __name__ == "__main__":
    unittest.main()

"""End-to-end routing flow against local fake OpenAI-compatible servers."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from integrations.routing import RouteRequest, TaskRouter, TierUnavailableError, load_routing_config
from tests.support import FakeProvider, provider_entry, write_config


class RoutingFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.usage_log = self.base / "usage.jsonl"

    def _provider(self, *args, **kwargs) -> FakeProvider:
        provider = FakeProvider(*args, **kwargs)
        self.addCleanup(provider.close)
        return provider

    def _router(self, **kwargs) -> TaskRouter:
        write_config(self.base, **kwargs)
        return TaskRouter(load_routing_config(self.base), usage_log=self.usage_log)

    def test_router_to_local_tier(self) -> None:
        local = self._provider(["local-a.gguf"], content="hasil lokal")
        cloud = self._provider(["cloud-default"], content="cloud")
        router = self._router(
            local_providers=[provider_entry("llama", local.url)],
            cloud_providers=[provider_entry("cloud", cloud.url, "cloud-default")],
        )
        result = router.complete(RouteRequest(task="tulis shell script untuk backup"))
        self.assertEqual(result.tier, "local")
        self.assertEqual(result.content, "hasil lokal")
        self.assertEqual(cloud.all_calls, 0)

    def test_router_to_cloud_tier_only_when_policy_allows(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"], content="hasil cloud")
        router = self._router(
            local_providers=[provider_entry("llama", local.url)],
            cloud_providers=[provider_entry("cloud", cloud.url, "cloud-default")],
        )
        result = router.complete(RouteRequest(task="analisis seluruh repo",
                                              category="long_context_analysis"))
        self.assertEqual(result.tier, "cloud")
        self.assertEqual(result.content, "hasil cloud")
        self.assertEqual(local.all_calls, 0)

        # Now disallow cloud completely.
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        local2 = self._provider(["local-a.gguf"])
        cloud2 = self._provider(["cloud-default"])
        router2 = self._router(
            local_providers=[provider_entry("llama", local2.url)],
            cloud_providers=[provider_entry("cloud", cloud2.url, "cloud-default")],
            privacy_mode="local-only",
        )
        with self.assertRaises(TierUnavailableError):
            router2.complete(RouteRequest(task="analisis seluruh repo",
                                          category="long_context_analysis"))
        self.assertEqual(cloud2.all_calls, 0)

    def test_same_tier_fallback_no_cross_tier_requests(self) -> None:
        local_primary = self._provider(["local-a.gguf"], fail_chat_times=10)
        local_second = self._provider(["local-a.gguf"], content="lokal cadangan")
        cloud = self._provider(["cloud-default"], content="cloud")
        router = self._router(
            local_providers=[
                provider_entry("local-primary", local_primary.url),
                provider_entry("local-second", local_second.url),
            ],
            cloud_providers=[provider_entry("cloud", cloud.url, "cloud-default")],
        )
        result = router.complete(RouteRequest(task="tulis shell script"))
        self.assertEqual(result.tier, "local")
        self.assertEqual(result.provider, "local-second")
        self.assertEqual(cloud.all_calls, 0)
        self.assertEqual(local_second.content, "lokal cadangan")

    def test_ambiguous_task_defaults_to_general_chat_local(self) -> None:
        local = self._provider(["local-a.gguf"], content="hai")
        router = self._router(local_providers=[provider_entry("local", local.url)])
        result = router.complete(RouteRequest(task="halo, apa kabar?"))
        self.assertEqual(result.category, "general_chat")
        self.assertEqual(result.provider, "local")
        self.assertEqual(local.chat_payloads[0]["messages"][0]["content"], "halo, apa kabar?")


if __name__ == "__main__":
    unittest.main()

"""Router behaviour tests: local priority, same-tier fallback, local-only."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from integrations.common import ConfigError
from integrations.routing import (
    NoTierError,
    RouteRequest,
    RoutingError,
    TaskRouter,
    TierUnavailableError,
    load_routing_config,
)
from tests.support import FakeProvider, provider_entry, write_config

REPO_ROOT = Path(__file__).resolve().parents[2]


class TaskRouterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.usage_log = self.base / "router-usage.jsonl"

    def _router(self, **config_args) -> TaskRouter:
        write_config(self.base, **config_args)
        return TaskRouter(load_routing_config(self.base), usage_log=self.usage_log)

    def _provider(self, *args, **kwargs) -> FakeProvider:
        provider = FakeProvider(*args, **kwargs)
        self.addCleanup(provider.close)
        return provider

    # -- classification ---------------------------------------------------
    def test_repo_classification(self) -> None:
        router = TaskRouter(load_routing_config(REPO_ROOT / "config"),
                            usage_log=self.base / "usage.jsonl")
        self.assertEqual(router.classify("perbaiki segfault pada program C dengan sanitizer"),
                         "debugging")
        self.assertEqual(router.classify("tolong tulis kode C dengan sanitizer"), "hard_coding")
        self.assertEqual(router.classify("buat halaman html dan css"), "soft_coding")
        self.assertEqual(router.classify("cari subdomain dengan subfinder dan scan port"),
                         "reconnaissance")
        self.assertEqual(router.classify("uji xss dan sqli di form login"), "web_security")
        self.assertEqual(router.classify("analisis seluruh repo ini"), "long_context_analysis")
        self.assertEqual(router.classify("halo, apa kabar?"), "general_chat")

    # -- local priority ---------------------------------------------------
    def test_local_priority_uses_local_and_not_cloud(self) -> None:
        local = self._provider(["local-a.gguf"], content="dari lokal")
        cloud = self._provider(["cloud-default"], content="dari cloud")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        result = router.complete(RouteRequest(task="tulis shell script", category="soft_coding"))
        self.assertEqual(result.tier, "local")
        self.assertEqual(result.provider, "local-a")
        self.assertEqual(result.model, "local-a.gguf")
        self.assertEqual(result.content, "dari lokal")
        self.assertGreaterEqual(local.chat_calls, 1)
        self.assertEqual(cloud.all_calls, 0)
        self.assertFalse(result.plan.local_only)

    def test_local_failure_does_not_switch_to_cloud(self) -> None:
        local = self._provider(["local-a.gguf"], fail_chat_times=5)
        cloud = self._provider(["cloud-default"], content="cloud")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
            retry_per_provider=1,
        )
        with self.assertRaises(TierUnavailableError) as ctx:
            router.complete(RouteRequest(task="tulis shell script", category="soft_coding"))
        self.assertEqual(ctx.exception.tier, "local")
        self.assertIn("local-a", str(ctx.exception))
        self.assertEqual(local.chat_calls, 2)  # 1 initial + 1 retry
        self.assertEqual(cloud.all_calls, 0)

    def test_local_fallback_stays_inside_local_tier(self) -> None:
        local_primary = self._provider(["local-a.gguf"], fail_chat_times=5)
        local_backup = self._provider(["local-a.gguf"], content="backup lokal")
        cloud = self._provider(["cloud-default"])
        router = self._router(
            local_providers=[
                provider_entry("local-primary", local_primary.url),
                provider_entry("local-backup", local_backup.url),
            ],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        result = router.complete(RouteRequest(task="tulis shell script", category="soft_coding"))
        self.assertEqual(result.tier, "local")
        self.assertEqual(result.provider, "local-backup")
        self.assertEqual(result.attempts, 2)
        self.assertEqual(cloud.all_calls, 0)

    def test_transient_local_error_retries_then_succeeds(self) -> None:
        local = self._provider(["local-a.gguf"], fail_chat_times=1, content="ok setelah retry")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            retry_per_provider=1,
        )
        result = router.complete(RouteRequest(task="tulis shell script", category="soft_coding"))
        self.assertEqual(result.provider, "local-a")
        self.assertEqual(result.attempts, 2)
        self.assertEqual(local.chat_calls, 2)

    # -- cloud selection and same-tier fallback ---------------------------
    def test_cloud_selected_when_local_lacks_capability(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"], content="jawaban cloud")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        plan = router.explain(RouteRequest(task="analisis seluruh repo", category="long_context_analysis"))
        self.assertEqual(plan["tier"], "cloud")
        self.assertIn("cloud", plan["reason"])
        result = router.complete(RouteRequest(task="analisis seluruh repo", category="long_context_analysis"))
        self.assertEqual(result.tier, "cloud")
        self.assertEqual(result.content, "jawaban cloud")
        self.assertEqual(local.all_calls, 0)

    def test_cloud_failover_stays_inside_cloud_tier(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud_primary = self._provider(["cloud-default"], fail_chat_times=5)
        cloud_backup = self._provider(["cloud-backup-default"], content="cloud backup")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[
                provider_entry("cloud-primary", cloud_primary.url, "cloud-default"),
                provider_entry("cloud-backup", cloud_backup.url, "cloud-backup-default"),
            ],
        )
        result = router.complete(RouteRequest(task="analisis seluruh repo",
                                              category="long_context_analysis"))
        self.assertEqual(result.tier, "cloud")
        self.assertEqual(result.provider, "cloud-backup")
        self.assertEqual(result.attempts, 2)
        self.assertEqual(local.all_calls, 0)

    def test_cloud_failure_never_falls_back_to_local(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"], fail_chat_times=5)
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        with self.assertRaises(TierUnavailableError) as ctx:
            router.complete(RouteRequest(task="analisis seluruh repo",
                                         category="long_context_analysis",
                                         tier="cloud"))
        self.assertEqual(ctx.exception.tier, "cloud")
        self.assertEqual(local.all_calls, 0)
        self.assertIn("TIDAK dikirim ke tier lain", str(ctx.exception))

    def test_cloud_models_endpoint_404_is_ok_when_model_configured(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"], models_404=True, content="cloud ok")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        result = router.complete(RouteRequest(task="analisis seluruh repo",
                                              category="long_context_analysis"))
        self.assertEqual(result.provider, "cloud-a")
        self.assertEqual(result.model, "cloud-default")
        self.assertEqual(local.all_calls, 0)

    # -- local-only and disabled tiers ------------------------------------
    def test_local_only_never_contacts_cloud(self) -> None:
        local = self._provider(["local-a.gguf"], content="lokal saja")
        cloud = self._provider(["cloud-default"], content="cloud")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        result = router.complete(RouteRequest(task="tulis shell script", category="soft_coding",
                                              local_only=True))
        self.assertEqual(result.tier, "local")
        self.assertTrue(result.plan.local_only)
        self.assertEqual(cloud.all_calls, 0)

        # Local cannot satisfy the requirement, but local-only must still fail
        # inside the local tier instead of contacting cloud.
        with self.assertRaises(TierUnavailableError):
            router.complete(RouteRequest(task="analisis seluruh repo",
                                         category="long_context_analysis",
                                         local_only=True))
        self.assertEqual(cloud.all_calls, 0)

    def test_local_only_rejects_explicit_cloud_tier(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"])
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        with self.assertRaises(NoTierError):
            router.choose_plan(RouteRequest(task="tulis shell script", category="soft_coding",
                                            local_only=True, tier="cloud"))
        self.assertEqual(local.all_calls, 0)
        self.assertEqual(cloud.all_calls, 0)

    def test_local_only_category_from_policy_never_contacts_cloud(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"])
        # local-a does not have long_context; policy forces this category local-only.
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
            local_only_categories=["long_context_analysis"],
        )
        plan = router.choose_plan(RouteRequest(task="analisis seluruh repo",
                                               category="long_context_analysis"))
        self.assertEqual(plan.tier, "local")
        self.assertTrue(plan.local_only)
        with self.assertRaises(TierUnavailableError):
            router.complete(RouteRequest(task="analisis seluruh repo",
                                         category="long_context_analysis"))
        self.assertEqual(cloud.all_calls, 0)

    def test_cloud_disabled_reports_clear_error(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"])
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
            cloud_enabled=False,
        )
        with self.assertRaises(NoTierError) as ctx:
            router.choose_plan(RouteRequest(task="analisis seluruh repo",
                                            category="long_context_analysis"))
        self.assertIn("cloud", str(ctx.exception).lower())
        self.assertEqual(local.all_calls, 0)
        self.assertEqual(cloud.all_calls, 0)

    def test_unavailable_provider_reports_clear_error(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"])
        url = local.url
        local.close()
        router = self._router(
            local_providers=[provider_entry("local-a", url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        with self.assertRaises(TierUnavailableError) as ctx:
            router.complete(RouteRequest(task="tulis shell script", category="soft_coding"))
        self.assertEqual(ctx.exception.tier, "local")
        self.assertIn("local-a", str(ctx.exception))
        self.assertEqual(cloud.all_calls, 0)

    # -- sensitive data guard ---------------------------------------------
    def test_sensitive_prompt_is_forced_local(self) -> None:
        local = self._provider(["local-a.gguf"], content="aman")
        cloud = self._provider(["cloud-default"], content="cloud")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        request = RouteRequest(
            task="analisis seluruh repo; api_key=super-rahasia-123",
            category="soft_coding",
        )
        plan = router.choose_plan(request)
        self.assertEqual(plan.tier, "local")
        self.assertTrue(plan.local_only)
        self.assertTrue(plan.sensitive)
        self.assertIn("sensitif", plan.reason)
        result = router.complete(request)
        self.assertEqual(result.tier, "local")
        self.assertEqual(cloud.all_calls, 0)

    def test_sensitive_prompt_never_uses_cloud_even_if_local_lacks_capability(self) -> None:
        local = self._provider(["local-a.gguf"], content="lokal")
        cloud = self._provider(["cloud-default"], content="cloud")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        request = RouteRequest(
            task="analisis seluruh repo, private key: -----BEGIN RSA PRIVATE KEY-----\nabc",
            category="long_context_analysis",
        )
        plan = router.choose_plan(request)
        self.assertEqual(plan.tier, "local")
        self.assertTrue(plan.sensitive)
        with self.assertRaises(TierUnavailableError):
            router.complete(request)
        self.assertEqual(cloud.all_calls, 0)

    def test_sensitive_prompt_rejects_explicit_cloud_tier(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"])
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
        )
        request = RouteRequest(
            task="password=rahasia123 tolong perbaiki",
            category="soft_coding",
            tier="cloud",
        )
        with self.assertRaises(NoTierError) as ctx:
            router.choose_plan(request)
        self.assertIn("sensitif", str(ctx.exception).lower())
        self.assertEqual(cloud.all_calls, 0)

    def test_sensitive_detection_can_be_disabled(self) -> None:
        local = self._provider(["local-a.gguf"])
        cloud = self._provider(["cloud-default"], content="cloud")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            cloud_providers=[provider_entry("cloud-a", cloud.url, "cloud-default")],
            sensitive_detection=False,
        )
        plan = router.choose_plan(RouteRequest(
            task="analisis seluruh repo; api_key=rahasia123",
            category="long_context_analysis",
        ))
        self.assertEqual(plan.tier, "cloud")
        self.assertFalse(plan.sensitive)

    # -- retry policy -----------------------------------------------------
    def test_non_transient_http_error_is_not_retried(self) -> None:
        local = self._provider(["local-a.gguf"], fail_chat_times=5, chat_status=401)
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            retry_per_provider=1,
        )
        with self.assertRaises(TierUnavailableError):
            router.complete(RouteRequest(task="tulis shell script", category="soft_coding"))
        self.assertEqual(local.chat_calls, 1)

    def test_transient_5xx_error_is_retried(self) -> None:
        local = self._provider(["local-a.gguf"], fail_chat_times=1, chat_status=503,
                               content="pulih")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url)],
            retry_per_provider=1,
        )
        result = router.complete(RouteRequest(task="tulis shell script", category="soft_coding"))
        self.assertEqual(result.content, "pulih")
        self.assertEqual(local.chat_calls, 2)

    # -- logging and secrets ----------------------------------------------
    def test_usage_log_records_events_without_secret(self) -> None:
        secret = "super-secret-token-12345"
        os.environ["TEST_LOCAL_API_KEY"] = secret
        self.addCleanup(os.environ.pop, "TEST_LOCAL_API_KEY", None)
        local = self._provider(["local-a.gguf"], content="aman")
        router = self._router(
            local_providers=[provider_entry("local-a", local.url, api_key_env="TEST_LOCAL_API_KEY")],
        )
        result = router.complete(RouteRequest(task="tulis shell script", category="soft_coding"))
        self.assertEqual(result.content, "aman")
        self.assertTrue(self.usage_log.is_file())
        text = self.usage_log.read_text(encoding="utf-8")
        self.assertNotIn(secret, text)
        events = [json.loads(line) for line in text.splitlines() if line.strip()]
        self.assertEqual(events[-1]["event"], "route_success")
        self.assertEqual(events[-1]["tier"], "local")
        self.assertEqual(events[-1]["provider"], "local-a")
        self.assertNotIn("messages", events[-1])

    def test_invalid_category_is_clear_error(self) -> None:
        router = self._router()
        with self.assertRaises(RoutingError):
            router.choose_plan(RouteRequest(task="x", category="unknown-category"))

    def test_invalid_fallback_policy_never_loads(self) -> None:
        write_config(self.base, fallback_policy="cross-tier")
        with self.assertRaises(ConfigError):
            load_routing_config(self.base)


if __name__ == "__main__":
    unittest.main()

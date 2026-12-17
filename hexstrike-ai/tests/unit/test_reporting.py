from core.context import AnalysisContext, Evidence, Finding, Severity
from services.reporting import ReportGenerator


def test_markdown_report_contains_evidence_and_limitations(settings, tmp_path):
    context = AnalysisContext(target="https://example.test", settings=settings)
    context.add_finding(
        Finding(
            title="Permissive CORS policy",
            severity=Severity.HIGH,
            module="web_security",
            target="https://example.test",
            description="Origin reflected",
            confidence=0.9,
            evidence=[Evidence("http_header", "Origin reflected", {"value": "*"})],
        )
    )
    reporter = ReportGenerator(settings)
    markdown = reporter.to_markdown(context)
    assert "Permissive CORS policy" in markdown
    assert "Evidence (http_header)" in markdown
    assert "Limitations" in markdown
    assert "unverified" in markdown


def test_report_write_creates_artifact(settings):
    context = AnalysisContext(target="https://example.test", settings=settings)
    settings.ensure_dirs()
    reporter = ReportGenerator(settings)
    path = reporter.write(context, "json")
    assert path.exists()
    assert str(path) in context.artifacts
    data = reporter.to_json(context)["report"]
    assert data["run_id"] == context.run_id


def test_secrets_are_redacted(settings):
    from dataclasses import replace

    secret_settings = replace(settings, api_token="super-secret-token")
    context = AnalysisContext(target="t", settings=secret_settings)
    context.note("debug value super-secret-token")
    markdown = ReportGenerator(secret_settings).to_markdown(context)
    assert "super-secret-token" not in markdown

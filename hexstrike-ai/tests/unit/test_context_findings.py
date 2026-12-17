import pytest

from core.context import AnalysisContext, Evidence, Finding, Severity
from core.exceptions import ValidationError


def make_finding(**overrides):
    data = dict(
        title="Missing security header",
        severity=Severity.LOW,
        module="web_security",
        target="https://example.test",
        confidence=0.7,
        evidence=[Evidence("http_header", "header absent", {"header": "CSP"})],
    )
    data.update(overrides)
    return Finding(**data)


def test_finding_requires_reasonable_confidence():
    with pytest.raises(ValidationError):
        make_finding(confidence=1.5)


def test_finding_requires_title():
    with pytest.raises(ValidationError):
        make_finding(title="   ")


def test_context_dedupes_and_keeps_strongest_severity():
    context = AnalysisContext(target="https://example.test")
    low = make_finding()
    high = make_finding(severity=Severity.HIGH, confidence=0.9)
    context.add_finding(low)
    context.add_finding(high)
    assert len(context.findings) == 1
    merged = context.findings[0]
    assert merged.severity is Severity.HIGH
    assert merged.confidence == 0.9
    assert len(merged.evidence) == 2


def test_context_summary_counts_by_severity():
    context = AnalysisContext(target="t")
    context.add_finding(make_finding())
    context.add_finding(make_finding(title="Other", severity=Severity.HIGH))
    summary = context.summary()
    assert summary["findings_total"] == 2
    assert summary["counts_by_severity"]["low"] == 1
    assert summary["counts_by_severity"]["high"] == 1
    assert summary["top_findings"][0]["severity"] == "high"


def test_context_tool_whitelist():
    context = AnalysisContext(allowed_tools=("nmap",))
    assert context.tool_allowed("nmap")
    assert not context.tool_allowed("gdb")
    assert AnalysisContext().tool_allowed("anything")


def test_finding_fingerprint_is_stable():
    first = make_finding()
    second = make_finding(id="different")
    assert first.fingerprint == second.fingerprint
    third = make_finding(metadata={"location": "/admin"})
    assert third.fingerprint != first.fingerprint

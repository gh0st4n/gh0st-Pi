from core.context import Severity
from integrations.radare2 import parse_json_stream
from services.result_processor import (
    dedupe_findings,
    finding_from_nuclei_item,
    parse_nmap_ports,
    parse_nuclei_jsonl,
    severity_from_cvss,
)


def test_parse_nmap_ports(fixture_text):
    ports = parse_nmap_ports(fixture_text("nmap_scan.txt"))
    assert {"port": 22, "protocol": "tcp", "state": "open", "service": "ssh"}.items() <= ports[0].items()
    assert len(ports) == 2
    assert ports[1]["service"] == "http"
    assert "nginx" in ports[1]["version"]


def test_parse_nuclei_jsonl_ignores_bad_lines(fixture_text):
    records = parse_nuclei_jsonl(fixture_text("nuclei.jsonl"))
    assert len(records) == 2
    assert records[0]["template-id"] == "CVE-2021-41773"


def test_nuclei_item_becomes_evidence_based_finding(fixture_text):
    records = parse_nuclei_jsonl(fixture_text("nuclei.jsonl"))
    finding = finding_from_nuclei_item(records[0], "https://target.example")
    assert finding.severity is Severity.CRITICAL
    assert finding.evidence
    assert "CVE-2021-41773" in finding.cve
    assert finding.status == "unverified"


def test_severity_from_cvss_thresholds():
    assert severity_from_cvss(9.8) is Severity.CRITICAL
    assert severity_from_cvss(7.1) is Severity.HIGH
    assert severity_from_cvss(5.0) is Severity.MEDIUM
    assert severity_from_cvss(0.1) is Severity.LOW


def test_parse_json_stream_handles_multiple_documents(fixture_text):
    documents = parse_json_stream(fixture_text("r2_output.json"))
    kinds = [type(document).__name__ for document in documents]
    assert "dict" in kinds
    assert "list" in kinds


def test_dedupe_findings_merges_same_fingerprint(fixture_text):
    records = parse_nuclei_jsonl(fixture_text("nuclei.jsonl"))
    finding = finding_from_nuclei_item(records[0], "https://target.example")
    duplicate = finding_from_nuclei_item(records[0], "https://target.example")
    duplicate.confidence = 0.9
    result = dedupe_findings([finding, duplicate])
    assert len(result) == 1
    assert result[0].confidence == 0.9
    assert len(result[0].evidence) == 2

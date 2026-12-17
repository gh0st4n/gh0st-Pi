import pytest

from types import SimpleNamespace

import pytest

from core.exceptions import ValidationError
from integrations.base import ParameterSpec, apply_tool_config
from integrations.ffuf import FfufAdapter
from integrations.nmap import NmapAdapter
from integrations.nuclei import NucleiAdapter
from integrations.radare2 import Radare2Adapter
from integrations.subfinder import SubfinderAdapter
from services.result_processor import parse_ffuf_silent, parse_subfinder_jsonl


def test_parameter_spec_required_and_choices():
    with pytest.raises(ValidationError):
        ParameterSpec("name", required=True).validate("")
    with pytest.raises(ValidationError):
        ParameterSpec("mode", choices=("a", "b")).validate("c")


def test_parameter_spec_integer_bounds():
    spec = ParameterSpec("n", "int", minimum=1, maximum=10)
    assert spec.validate("5") == 5
    with pytest.raises(ValidationError):
        spec.validate("11")


def test_parameter_spec_rejects_control_characters():
    with pytest.raises(ValidationError):
        ParameterSpec("x").validate("a\nb")


def test_nmap_builds_argv_without_shell():
    adapter = NmapAdapter()
    argv = adapter.build_command(
        {"target": "127.0.0.1", "scan_type": "-sV", "ports": "22,80", "additional_args": "-T4 -Pn"}
    )
    assert argv[0] == "nmap"
    assert argv[-2:] == ["--", "127.0.0.1"]
    assert "-p" in argv and "22,80" in argv


def test_nmap_rejects_injected_argument():
    adapter = NmapAdapter()
    with pytest.raises(ValidationError):
        adapter.validate_params(
            {"target": "127.0.0.1", "scan_type": "-sV", "additional_args": "-oN /tmp/out; id"}
        )


def test_unknown_parameter_rejected():
    adapter = NmapAdapter()
    with pytest.raises(ValidationError):
        adapter.validate_params({"target": "127.0.0.1", "shell": "id"})


def test_nuclei_requires_target_and_valid_severity():
    adapter = NucleiAdapter()
    with pytest.raises(ValidationError):
        adapter.validate_params({})
    with pytest.raises(ValidationError):
        adapter.validate_params({"target": "example.com", "severity": "urgent"})
    cleaned = adapter.validate_params({"target": "example.com", "severity": "high"})
    assert cleaned["severity"] == "high"


def test_nuclei_adds_scheme_and_jsonl():
    adapter = NucleiAdapter()
    argv = adapter.build_command({"target": "example.com", "severity": "", "tags": "", "templates": ""})
    assert "https://example.com" in argv
    assert "-jsonl" in argv


def test_radare2_rejects_missing_binary(tmp_path):
    adapter = Radare2Adapter()
    with pytest.raises(ValidationError):
        adapter.validate_params({"binary": str(tmp_path / "nope")})


def test_config_metadata_is_applied():
    adapter = apply_tool_config(NmapAdapter(), {"risk": "high", "timeout": 42, "enabled": False})
    assert adapter.risk == "high"
    assert adapter.timeout == 42
    assert adapter.requires_approval is True
    assert adapter.available() is False


def test_config_rejects_unknown_parameter_name():
    with pytest.raises(Exception):
        apply_tool_config(NmapAdapter(), {"parameters": [{"name": "target"}, {"name": "bogus"}]})


def test_ffuf_builds_argv_and_appends_fuzz(tmp_path):
    wordlist = tmp_path / "words.txt"
    wordlist.write_text("admin\n", encoding="utf-8")
    adapter = FfufAdapter()
    cleaned = adapter.validate_params({
        "target": "http://127.0.0.1:8080",
        "wordlist": str(wordlist),
        "extensions": "php,html",
    })
    argv = adapter.build_command(cleaned)
    assert argv[:2] == ["ffuf", "-s"]
    assert "http://127.0.0.1:8080/FUZZ" in argv
    assert "-e" in argv and "php,html" in argv
    assert adapter.requires_approval is True
    assert adapter.target_param == "target"
    parsed = adapter.parse(
        SimpleNamespace(stdout="http://x/admin [Status: 200, Size: 42, Words: 2, Lines: 3, Duration: 1ms]\n"),
        cleaned,
    )
    assert parsed["match_count"] == 1
    assert parsed["matches"][0]["url"] == "http://x/admin"


def test_ffuf_rejects_bad_target_and_unknown_parameter(tmp_path):
    wordlist = tmp_path / "words.txt"
    wordlist.write_text("admin\n", encoding="utf-8")
    adapter = FfufAdapter()
    with pytest.raises(ValidationError):
        adapter.validate_params({"target": "ftp://127.0.0.1", "wordlist": str(wordlist)})
    with pytest.raises(ValidationError):
        adapter.validate_params({
            "target": "http://127.0.0.1",
            "wordlist": str(wordlist),
            "threads": 50,
        })


def test_ffuf_and_subfinder_parsers_ignore_noise():
    matches = parse_ffuf_silent(
        "http://x/admin [Status: 200, Size: 42, Words: 2, Lines: 3, Duration: 1ms]\nnoise\n"
    )
    assert matches == [{"url": "http://x/admin", "status": 200, "size": 42}]
    hosts = parse_subfinder_jsonl(
        '{"host": "a.example.com", "source": "crtsh", "ip": "1.2.3.4"}\n'
        'not json\n'
    )
    assert hosts == [{"host": "a.example.com", "source": "crtsh", "ip": "1.2.3.4"}]


def test_subfinder_builds_argv_and_validates_domain():
    adapter = SubfinderAdapter()
    cleaned = adapter.validate_params({
        "domain": "example.com",
        "sources": "crtsh,dnsdumpster",
    })
    argv = adapter.build_command(cleaned)
    assert argv == [
        "subfinder", "-d", "example.com", "-silent", "-json",
        "-sources", "crtsh,dnsdumpster",
    ]
    with pytest.raises(ValidationError):
        adapter.validate_params({"domain": "bad domain", "sources": ""})
    with pytest.raises(ValidationError):
        adapter.validate_params({"domain": "example.com", "sources": "bad source!"})

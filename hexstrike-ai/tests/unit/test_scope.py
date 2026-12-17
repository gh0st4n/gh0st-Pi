import pytest

from core.exceptions import ScopeViolation
from core.scope import Scope, ScopeEnforcer, extract_host


def test_extract_host_from_url_hostport_and_cidr():
    assert extract_host("https://api.example.com:8443/path?q=1") == "api.example.com"
    assert extract_host("127.0.0.1:8888") == "127.0.0.1"
    assert extract_host("10.0.0.0/8") == "10.0.0.0"
    assert extract_host("[::1]:8888") == "::1"


def test_local_mode_allows_private_and_blocks_public():
    enforcer = ScopeEnforcer("local")
    assert enforcer.validate("http://127.0.0.1:8888") == "http://127.0.0.1:8888"
    assert enforcer.validate("localhost") == "localhost"
    with pytest.raises(ScopeViolation):
        enforcer.validate("https://example.com")


def test_allowlist_mode_accepts_wildcard_only():
    enforcer = ScopeEnforcer("allowlist", allowed=("*.example.org",))
    assert enforcer.validate("api.example.org")
    with pytest.raises(ScopeViolation):
        enforcer.validate("example.net")


def test_deny_rule_wins_over_allow_rule():
    scope = Scope.from_dict({"in_scope": ["*.example.com"], "out_of_scope": ["admin.example.com"]})
    assert scope.check("app.example.com")[0] is True
    allowed, reason = scope.check("admin.example.com")
    assert allowed is False
    assert "deny" in reason


def test_scope_document_restricts_enforcer():
    enforcer = ScopeEnforcer("open", scope=Scope.from_dict({"in_scope": ["lab.internal"]}))
    assert enforcer.validate("lab.internal")
    with pytest.raises(ScopeViolation):
        enforcer.validate("other.internal")


def test_open_mode_accepts_public_targets():
    assert ScopeEnforcer("open").validate("example.com") == "example.com"


def test_empty_target_rejected():
    with pytest.raises(ScopeViolation):
        ScopeEnforcer("open").validate("")

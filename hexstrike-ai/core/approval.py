"""Human approval gate for active or intrusive actions."""

from __future__ import annotations

import hmac
from dataclasses import dataclass, field
from typing import Iterable, FrozenSet

from core.exceptions import ApprovalRequired

ACTIVE_TESTING = "active_testing"
EXPLOIT_EXECUTION = "exploit_execution"
DESTRUCTIVE_TOOL = "destructive_tool"
# Form submission and script execution inside the browser change application
# state, so they can require human approval like the other sensitive actions.
SENSITIVE_BROWSER_ACTION = "sensitive_browser_action"


@dataclass(frozen=True)
class ApprovalState:
    """Result of an approval check for one run."""

    granted_actions: FrozenSet[str] = field(default_factory=frozenset)

    def allows(self, action: str) -> bool:
        return action in self.granted_actions


NO_APPROVAL = ApprovalState()


def _token_matches(expected: str, provided: str) -> bool:
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


def grant(settings, token: str | None, actions: Iterable[str]) -> ApprovalState:
    """Validate the token and return the granted action set."""
    actions = frozenset(actions)
    if not settings.require_approval:
        return ApprovalState(granted_actions=actions)
    expected = settings.approval_token
    if not expected:
        raise ApprovalRequired(
            "Approval is required but no HEXSTRIKE_APPROVAL_TOKEN is configured. "
            "Set the token, or disable approval only for isolated test systems."
        )
    if not token or not _token_matches(expected, token):
        raise ApprovalRequired(
            "A valid approval token is required for this action",
            details={"required_actions": sorted(actions)},
        )
    return ApprovalState(granted_actions=actions)


def require(settings, state: ApprovalState | None, action: str) -> None:
    """Raise when the action is neither approved nor approval-free by policy."""
    if not settings.require_approval:
        return
    if state is not None and state.allows(action):
        return
    raise ApprovalRequired(
        f"Action '{action}' needs human approval. Send an approval token with the request.",
        details={"required_actions": [action]},
    )

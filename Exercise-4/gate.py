"""
Exercise-4 — Session state for prerequisite-based policy enforcement (AML gate)

Mirrors Exercise-3/gate.py `SessionState` pattern but for AML compliance:
transfer_funds requires prior passing aml_check in current session.

Decision framework:
  hooks enforce 100% requirements (regulatory, financial, security)
  prompts handle preferences (tone, ordering, phrasing) — ~92-95% compliance

Without hook: prompt "Always run AML before transfers" achieves ~95% compliance
With hook: 0% failure — transfer_funds physically blocked until aml_check pass
A single missed AML check can result in legal penalties — 95% is not acceptable.

Also tracks refund escalations for audit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

@dataclass
class SessionState:
    """Session-scoped ground truth for prerequisite and threshold gates."""
    # AML prerequisite gate
    aml_passed: bool = False
    aml_customer_id: str | None = None
    aml_check_id: str | None = None

    # Refund threshold audit
    refund_escalations: list[dict[str, Any]] = field(default_factory=list)

    # Tool call log (mirrors Exercise-3/gate.py:tool_call_log)
    tool_call_log: list[dict[str, Any]] = field(default_factory=list)

    def is_aml_verified(self) -> bool:
        return self.aml_passed and self.aml_customer_id is not None

    def record_aml_pass(self, customer_id: str, check_id: str) -> None:
        self.aml_passed = True
        self.aml_customer_id = customer_id
        self.aml_check_id = check_id

    def reset(self) -> None:
        self.aml_passed = False
        self.aml_customer_id = None
        self.aml_check_id = None
        self.refund_escalations.clear()
        self.tool_call_log.clear()

# Singleton — same pattern as Exercise-3/gate.py:50 session
session = SessionState()

def reset_session() -> None:
    session.reset()

# ---------------------------------------------------------------------------
# Enforcement spectrum — deterministic exception doctrine (FDE)
# See Exercise-3/gate.py:ENFORCEMENT_SPECTRUM for base pattern
# ---------------------------------------------------------------------------

ENFORCEMENT_SPECTRUM = """
Enforcement spectrum (decision framework):

  Prompt-based guidance  — ~92-95% compliance (probabilistic, next-token prediction)
    Example: "Always run aml_check before transfer_funds" / "Always normalise dates"
    Use for: preferences — tone, ordering, phrasing, formatting
    Verdict: DISTRACTOR for 100% requirements

  Programmatic enforcement — 100% / 0% failure (deterministic, code-level gates)
    PreToolUse: blocks transfer_funds until aml_passed; blocks refund > $500
    PostToolUse: normalises all date/status formats before model sees them
    Use for: 100% requirements — financial ($500 threshold), compliance (AML),
             security, regulatory, data normalisation (canonical schema)
    Verdict: ONLY correct answer for 100% requirements

Rule: If requirement demands 100% (regulatory/compliance/financial/schema),
      hooks are the ONLY correct answer. Prompts are distractors.
Exam warning: PostToolUse CANNOT block — by then tool already executed.
              PreToolUse is the only correct direction for policy enforcement.
"""

# ---------------------------------------------------------------------------
# SDK hook wiring (mirrors Exercise-3/gate.py:SDK_HOOKS_EXAMPLE)
# ---------------------------------------------------------------------------

SDK_HOOKS_EXAMPLE = {
    "description": "SDK hook wiring for Exercise-4 — deterministic guarantees",
    "ClaudeCodeOptions": {
        "hooks": {
            "PostToolUse": [
                {"matcher": "tool_a_lookup", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
                {"matcher": "tool_b_lookup", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
                {"matcher": "tool_c_lookup", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
                {"matcher": "aml_check", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
            ],
            "PreToolUse": [
                {"matcher": "process_refund", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
                {"matcher": "transfer_funds", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
            ],
        }
    }
}

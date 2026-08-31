"""
Prerequisite Gate — Deterministic enforcement (Exam Step 2)

Prompt-based guidance ("Always verify before refunding") is probabilistic: 92% success, 8% failure.
Programmatic gate is deterministic: 0% failure — physically blocks process_refund until verified.

This module implements the gate as:
  1) Session-level state tracker (has get_customer returned verified customer_id?)
  2) PreToolUse hook that denies process_refund if pre-condition not met
  3) Also shown as Claude Agent SDK hook config for real SDK wiring

Exam rule: For financial / security / compliance operations, ALWAYS use programmatic enforcement.
Prompt-only answers are distractors — reject them.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tools import _process_refund_impl, get_customer as _get_customer_impl


# ---------------------------------------------------------------------------
# Session state — tracks verification across tool calls in a single session
# ---------------------------------------------------------------------------
@dataclass
class SessionState:
    verified_customer_id: str | None = None
    verified: bool = False
    verification_source: str | None = None  # identifier that was verified
    tool_call_log: list[dict[str, Any]] = field(default_factory=list)

    def mark_verified(self, customer_id: str, identifier: str) -> None:
        self.verified_customer_id = customer_id
        self.verified = True
        self.verification_source = identifier

    def reset(self) -> None:
        self.verified_customer_id = None
        self.verified = False
        self.verification_source = None
        self.tool_call_log.clear()

    def is_verified(self) -> bool:
        return self.verified and self.verified_customer_id is not None


# Global session (single-session demo; in production use per-conversation/session id)
session = SessionState()


# ---------------------------------------------------------------------------
# Gated wrappers — these are what the agent loop dispatches to
# ---------------------------------------------------------------------------
def gated_get_customer(identifier: str) -> dict[str, Any]:
    """Calls get_customer and updates session verification state."""
    result = _get_customer_impl(identifier)
    session.tool_call_log.append({"tool": "get_customer", "input": {"identifier": identifier}, "output": result})
    if result.get("verified") and result.get("customer_id"):
        session.mark_verified(result["customer_id"], identifier)
    return result


def gated_process_refund(customer_id: str, amount: float) -> dict[str, Any]:
    """
    Prerequisite gate: blocks unless get_customer returned verified customer_id in this session.

    Deterministic check — no LLM judgment involved.
    The model cannot bypass this by choosing to skip verification; the code blocks the call.
    """
    # Log attempt
    session.tool_call_log.append(
        {"tool": "process_refund", "input": {"customer_id": customer_id, "amount": amount}, "gated": True}
    )

    # ---- GATE CHECK ----
    if not session.is_verified():
        return {
            "error": "BLOCKED_BY_PREREQUISITE_GATE",
            "message": "Cannot process refund — customer identity not verified. Please call get_customer first and confirm verification.",
            "hint": "Call get_customer with the customer's name or email to verify identity before retrying process_refund.",
            # SDK hook equivalent would return: {"decision": "block", "reason": "..."}
        }

    # Optional: enforce that the refund customer_id matches the verified one
    if customer_id != session.verified_customer_id:
        return {
            "error": "CUSTOMER_MISMATCH",
            "message": f"Refund customer_id '{customer_id}' does not match verified customer '{session.verified_customer_id}'. Verify the correct customer.",
        }

    # Gate passed → execute
    result = _process_refund_impl(customer_id, amount)
    return result


def reset_session() -> None:
    session.reset()


# ---------------------------------------------------------------------------
# Claude Agent SDK hook configs — how the same gate is wired as SDK hooks
# ---------------------------------------------------------------------------
# In the real Claude Agent SDK, this gate is implemented as a PreToolUse hook on
# process_refund. The SDK calls the hook before the tool executes; the hook can
# return {"decision":"block", "reason":"..."} to deny execution.

SDK_HOOKS_EXAMPLE = {
    # Messages API / Agent SDK equivalent: PreToolUse hook
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "process_refund",  # only intercept process_refund
                "hooks": [
                    {
                        "type": "command",
                        "command": "python hooks/pre_tool_use_gate.py",
                        # handler below is the Python equivalent
                    }
                ],
            }
        ],
        # Also used in this exercise (covered below Workflow Enforcement and Handoff):
        "SubagentStart": [
            {
                "hooks": [{"type": "command", "command": "python hooks/subagent_start.py"}]
            }
        ],
        "SubagentStop": [
            {
                "hooks": [{"type": "command", "command": "python hooks/subagent_stop.py"}]
            }
        ],
        "PostToolUse": [
            {
                "matcher": "Agent",  # reshape coordinator view via updatedToolOutput
                "hooks": [{"type": "command", "command": "python hooks/post_tool_use_agent.py"}]
            }
        ],
    }
}

# Python handler that the PreToolUse hook would invoke (same logic as gated_process_refund)
def pre_tool_use_gate_hook(tool_name: str, tool_input: dict[str, Any]) -> dict[str, Any]:
    """
    SDK PreToolUse hook handler signature (simplified).
    Input:  {"tool_name": "process_refund", "tool_input": {"customer_id": "...", "amount": ...}}
    Output: {"decision": "allow"} or {"decision": "block", "reason": "..."}

    This is the SDK-native spelling of the prerequisite gate. Use this in ClaudeCodeOptions(hooks=...).
    """
    if tool_name != "process_refund":
        return {"decision": "allow"}
    if not session.is_verified():
        return {
            "decision": "block",
            "reason": "Cannot process refund — customer identity not verified. Please call get_customer first.",
        }
    if tool_input.get("customer_id") != session.verified_customer_id:
        return {
            "decision": "block",
            "reason": f"Refund customer_id does not match verified customer '{session.verified_customer_id}'.",
        }
    return {"decision": "allow"}


# ---------------------------------------------------------------------------
# Enforcement spectrum docs — for README and exam decision rule
# ---------------------------------------------------------------------------
ENFORCEMENT_SPECTRUM = """
Enforcement spectrum (Task 1.4):

  Prompt-based guidance  — probabilistic (~92% success, 8% failure)
    Example: system prompt "Always verify before refunding"
    Use for: low-stakes (formatting, style, output ordering)

  Programmatic enforcement — deterministic (0% failure)
    Example: this gate, PreToolUse hook blocking process_refund, prerequisite check in code
    Use for: financial (refunds/payments), security (identity/access), compliance (AML/regulatory)

Exam decision rule: If a single failure causes financial loss / security breach / compliance violation,
                     the ONLY correct answer is programmatic enforcement.
                     Prompt improvements (stronger instructions, few-shot) are distractors.
"""

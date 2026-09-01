"""
SDK Hooks — Deterministic, programmatic control over agent actions, subagent lifecycles, and tool execution.

SDK hooks provide deterministic, programmatic control over agent actions, subagent lifecycles,
and tool execution — replacing probabilistic prompt guidance with code-level guarantees.

Covers the full Claude Agent SDK hook surface the exam expects under this category:

  PreToolUse / PostToolUse  — block or observe tool execution (gate lives here)
  SubagentStart / SubagentStop — lifecycle hooks for subagent management
  Subagent-scoped hooks      — per-agent Pre/PostToolUse in AgentDefinition frontmatter
  Stop → SubagentStop auto-conversion — Stop hooks in subagent frontmatter become SubagentStop at runtime

Four real-world patterns (see WORKFLOW_ENFORCEMENT.md §6 for deep dive):

  1. Financial Guardrails & Spawning Gates (PreToolUse)
     • Scenario: e-commerce / support pipeline — agent can refund or delegate to subagents.
     • Mechanism: PreToolUse intercepts tool execution before it runs.
     • Real-world: Refund Limits — inspect amount; if >$500 → block/rewrite to require supervisor;
                  Spawning Protection — validate permission before allowing Agent/Task tool.

  2. Data Scrubbing & Output Reshaping (PostToolUse)
     • Scenario: DB/web subagent returns PII/HIPAA or raw payload bloating context window.
     • Mechanism: PostToolUse intercepts raw output via updatedToolOutput before history append.
     • Real-world: PII Sanitization — mask SSN/phone/credentials;
                  Coordinator View Reshaping — condense raw returns into structured metadata.

  3. SubagentStart — Strictly Observational; Context Injection & Telemetry
     • Mechanism: SubagentStart cannot block spawning; injects additionalContext + logs telemetry.
     • Business: tenant compliance disclaimers (GDPR Art.28), tier routing (SLA/entitlement injection),
       cost-center audit (Datadog/Snowflake chargeback).
     • Technical: OTel span propagation, ephemeral sandbox provisioning, budget/cache-key injection.

  4. Quality Assurance & Handoff Validation (SubagentStop)
     • Scenario: coordinator delegates research — subagent returns incomplete findings / missing metadata.
     • Mechanism: SubagentStop intercepts completion (decision:block + reason) to prevent premature termination.
     • Real-world: Deterministic Validation — check required fields (source_url, JSON schema keys) exist;
                  Automatic Refinement — reject + send back with error context to fix gaps.

Role summary (exam traps):
  SubagentStart — observational only (receives type+id, can log/inject context, CANNOT block/modify spawning)
                  To enforce spawning rules (rate limits, required context), attach PreToolUse to the Agent/Task tool.
  SubagentStop  — can gate completion: return {"decision":"block","reason":"..."} sends subagent back to work
                  Does NOT transform output — use PostToolUse on Agent tool with updatedToolOutput for that.
  PreToolUse    — can deny or rewrite the outgoing invocation BEFORE it runs (e.g., refund gate)
  PostToolUse   — can replace/ redact what the coordinator sees (updatedToolOutput)
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# SDK-style types (so exercise runs without installing claude-code-sdk)
# Swap with real import for live SDK:
#   from claude_agent_sdk import AgentDefinition, ClaudeCodeOptions
# ---------------------------------------------------------------------------
try:
    from claude_code_sdk import AgentDefinition as SDKAgentDef, ClaudeCodeOptions as SDKOptions  # type: ignore
    HAS_SDK = True
except ImportError:
    try:
        from claude_agent_sdk import AgentDefinition as SDKAgentDef, ClaudeCodeOptions as SDKOptions  # type: ignore
        HAS_SDK = True
    except ImportError:
        HAS_SDK = False
        SDKAgentDef = None  # type: ignore
        SDKOptions = None  # type: ignore

# ---------------------------------------------------------------------------
# Hook handler stubs — mirror real SDK hook payloads
# ---------------------------------------------------------------------------

def handle_subagent_start(payload: dict[str, Any]) -> dict[str, Any]:
    """
    SubagentStart hook — Strictly Observational; Context Injection & Telemetry (Patterns 1-6).

    A SubagentStart hook is strictly observational — it CANNOT block spawning (requires PreToolUse
    on Agent/Task: handle_pre_tool_use). It CAN log telemetry and inject additionalContext into
    the subagent's initial context window.

    Hook Mechanism: fires AFTER coordinator's Agent/Task spawns subagent.
      Receives: {"subagent_type": "...", "subagent_id": "...", "prompt": "..."}
      Returns: {} (observe-only) or {"additionalContext": "..."} (inject into subagent's first turn).
      Never returns decision:block — spawning already committed.

    3 Real-World Business Use Cases (see WORKFLOW_ENFORCEMENT.md §6.3 for deep dive):
      1. Tenant-Specific Compliance — inspect organization_id → inject GDPR Article 28 / jurisdictional
         disclaimers without bloating coordinator prompt.
      2. Dynamic Enterprise KB & Tier Routing — read customer tier (gate.py:SessionState) → inject SLA /
         entitlement / warranty policy via additionalContext for tier-appropriate resolution.
      3. Departmental Cost-Center Tagging & Audit — log immutable event to Datadog/Snowflake with
         parent workflow ID, subagent persona, user/department, timestamp for chargeback.

    3 Highly Technical Use Cases:
      1. Distributed Tracing & OTel Span Propagation — init child trace_id/span_id linked to parent
         OTel trace, inject traceparent header via additionalContext for APM visibility.
      2. Ephemeral Sandbox & Workspace Provisioning — async provision Docker/scratch DB, pass endpoint
         + token via additionalContext (just-in-time, decoupled from prompt).
      3. Dynamic Budgets & Ephemeral Cache Injection — calculate remaining token/runtime budget from
         Redis/state store, inject bounds + cache keys into additionalContext under hub-and-spoke isolation.

    Trap: to prevent runaway/unauthorized spawning, use PreToolUse on Agent/Task, not SubagentStart.
    """
    print(f"[Hook:SubagentStart] subagent_type={payload.get('subagent_type')} id={payload.get('subagent_id')}")
    # Example: inject additional context
    # return {"additionalContext": "Customer is premium tier — prioritize refund."}
    return {}  # empty = no injection, just observation


def handle_subagent_stop(payload: dict[str, Any]) -> dict[str, Any]:
    """
    SubagentStop hook — Quality Assurance & Handoff Validation (Pattern 3).

    Hook Mechanism: intercepts completion (decision:block + reason) to prevent premature termination.
    Scenario: research coordinator delegates topic analysis — subagent returns incomplete findings / missing metadata.

    Real-World:
      Deterministic Validation — programmatically checks required fields (source URLs, citation keys,
        JSON schema keys / 5 handoff fields) exist before allowing completion.
      Automatic Refinement — if validation fails, rejects stop request and sends subagent back into
        loop with specific error context to fix gaps before handing control to coordinator.

    Receives: {"subagent_id": "...", "final_message": "...", "output": ...}
    Return {"decision":"block","reason":"..."} to send subagent back to keep working.
    Does NOT transform output — that is PostToolUse on Agent tool.
    """
    # Example: validate handoff summary schema before allowing subagent to finish
    output = payload.get("output") or payload.get("final_message") or ""
    output_str = json.dumps(output) if isinstance(output, dict) else str(output)
    # If handoff is required to have 5 fields, block if incomplete
    if "handoff" in output_str.lower():
        try:
            data = output if isinstance(output, dict) else json.loads(output_str)
            # Expect structured handoff — check required fields
            if isinstance(data, dict) and "customer_id" in data:
                if not data.get("customer_id") or not data.get("recommended_action"):
                    return {"decision": "block", "reason": "Handoff missing required fields (customer_id, recommended_action). Please complete all 5 fields before finishing."}
        except Exception:
            pass
    print(f"[Hook:SubagentStop] subagent_id={payload.get('subagent_id')} — allowing completion")
    return {"decision": "allow"}


def handle_pre_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    """
    PreToolUse hook — Financial Guardrails & Spawning Gates (Pattern 1).

    Hook Mechanism: intercepts tool execution BEFORE it runs — can deny or rewrite invocation.
    Scenario: e-commerce / support pipeline where agent can initiate refunds or delegate to subagents.

    Two distinct uses:
      (a) Gate on business tools (process_refund) — deny if unverified; Refund Limits — if amount >$500
          rewrite payload or block to require human supervisor approval.
      (b) Gate on Agent/Task tool itself — Spawning Protection — validate permission before allowing
          coordinator to invoke Agent/Task, preventing runaway creation or unauthorized delegation.
    """
    tool_name = payload.get("tool_name") or payload.get("tool") or ""
    tool_input = payload.get("tool_input") or payload.get("input") or {}

    # (b) Example: enforce that coordinator passed structured findings to synthesis subagent
    if tool_name in ("Agent", "Task"):
        subagent_type = tool_input.get("subagent_type") or tool_input.get("agent") or ""
        prompt = tool_input.get("prompt") or ""
        if subagent_type == "synthesis_agent" and "source_url" not in prompt and "page_number" not in prompt:
            return {
                "decision": "block",
                "reason": "Synthesis agent requires structured findings with source_url/page_number — coordinator stripped metadata. Pass full Finding array.",
            }
        return {"decision": "allow"}

    # (a) Refund gate delegates to gate.pre_tool_use_gate_hook session check
    if tool_name == "process_refund":
        from gate import pre_tool_use_gate_hook

        return pre_tool_use_gate_hook(tool_name, tool_input)
    return {"decision": "allow"}


def handle_post_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    """
    PostToolUse hook — Data Scrubbing & Output Reshaping (Pattern 2).

    A PostToolUse hook intercepts and mutates tool execution results BEFORE they are returned
    to the coordinator via the updatedToolOutput field. When applied to the Agent or Task
    spawning tool, it reshapes the subagent's returned payload into the coordinator's message history.

    Hook Mechanism: intercepts raw output via updatedToolOutput BEFORE it is appended to message history.
    Receives: {"tool_name": "...", "tool_input": ..., "tool_output": ...}
    Return {"updatedToolOutput": "..."} to replace the tool result before the model reads it.
    Only hook that can transform coordinator view — SubagentStop can only block.

    All Core Use Cases:
      1. Metadata & Citation Structuring — enforces provenance fields (source_url, page_number, timestamps)
         on raw subagent returns to prevent downstream synthesis attribution failures.
      2. Context Window Optimization & Summarization — truncates/summarizes verbose payloads before
         cluttering coordinator's limited token budget.
      3. Sensitive Data Scrubbing & Compliance (PII/HIPAA) — sanitizes DB/search/API results by
         masking PII/credentials programmatically (GDPR/HIPAA).
      4. Schema Normalization — transforms unstructured text / varying dict shapes into strict unified
         JSON schema expected by coordinator (e.g., HandoffSummary, Finding).
      5. Telemetry & Error Extraction — parses raw outputs to inject latency / metrics / clean error codes
         without changing core model prompts.

    Real-World Examples (see WORKFLOW_ENFORCEMENT.md §6.2 for deep dive):
      • PII Sanitization — masks SSN/phone/credentials (regex → [REDACTED_PII]) before Claude processes.
      • Coordinator View Reshaping — condenses raw tool/subagent returns into structured metadata
        (Finding {claim, source_url, page_number}) so synthesis gets clean attribution.
      • Context Pruning — extracts semantic highlights from multi-MB PDFs, 50k→1.5k tokens.
      • And: metadata envelope + schema normalization + telemetry injection.
    """
    tool_name = payload.get("tool_name") or payload.get("tool") or ""
    # Example: redact sensitive data from Agent tool result before coordinator sees it
    if tool_name in ("Agent", "Task"):
        output = payload.get("tool_output") or ""
        # In real hook, would sanitize here; demo: no-op pass-through
        # return {"updatedToolOutput": sanitized_output}
        pass
    print(f"[Hook:PostToolUse] tool={tool_name} — observed")
    return {}  # no replacement


# ---------------------------------------------------------------------------
# Subagent-scoped hooks — defined per AgentDefinition
# ---------------------------------------------------------------------------
# In SDK, AgentDefinition frontmatter can include its own hooks that only fire
# for that subagent's tool calls — not coordinator or other subagents.
#
# Example: billing subagent has its own PreToolUse that caps refunds,
# while technical support subagent has no such restriction.

SUBAGENT_HOOKS_EXAMPLE = {
    "billing_agent": {
        "description": "Handles refunds and billing — capped at $500 without human approval",
        "prompt": "You handle billing operations. Use get_customer, lookup_order, process_refund.",
        "tools": ["get_customer", "lookup_order", "process_refund"],
        # Subagent-scoped hook: extra cap inside the subagent itself
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "process_refund",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python hooks/billing_cap.py",
                            # billing_cap.py: if amount > 500 → {"decision":"block","reason":"Refund exceeds $500 subagent limit — escalate."}
                        }
                    ],
                }
            ]
        },
    },
    "support_agent": {
        "description": "Handles general support — no financial cap",
        "tools": ["get_customer", "lookup_order"],
        # No refund cap hook here — different policy per subagent
    },
}

# ---------------------------------------------------------------------------
# Stop → SubagentStop auto-conversion
# ---------------------------------------------------------------------------
# When a subagent's frontmatter defines Stop hooks, the SDK automatically converts
# them to SubagentStop events at runtime. So you can write:
#
#   ---
#   hooks:
#     Stop:
#       - command: python hooks/cleanup.py
#   ---
#
# and it will fire as SubagentStop when the subagent completes. This is how
# subagents define their own cleanup/validation without coordinator wiring.
AUTO_CONVERSION_DOC = """
Subagent frontmatter Stop → SubagentStop auto-conversion:

  AgentDefinition frontmatter:
    hooks:
      Stop:
        - hooks: [{type: command, command: "python validate_handoff.py"}]

  Runtime: SDK converts Stop to SubagentStop event, handler receives
           {"subagent_id": "...", "final_message": "..."}.

  This lets subagents own their completion validation (e.g., handoff schema check)
  without coordinator-level hook configuration.
"""

# ---------------------------------------------------------------------------
# Unified hooks config for ClaudeCodeOptions (reference)
# ---------------------------------------------------------------------------
# Pass this to ClaudeCodeOptions(hooks=...) or .claude/settings.json hooks section
UNIFIED_HOOKS_CONFIG: dict[str, Any] = {
    "PreToolUse": [
        {"matcher": "process_refund", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
        {"matcher": "Agent", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
        {"matcher": "Task", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
    ],
    "PostToolUse": [
        {"matcher": "Agent", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
        {"matcher": "Task", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
    ],
    "SubagentStart": [{"hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_subagent_start(...)'"}]}],
    "SubagentStop": [{"hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_subagent_stop(...)'"}]}],
}

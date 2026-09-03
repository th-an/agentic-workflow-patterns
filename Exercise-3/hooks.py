"""
SDK Hooks — Deterministic, programmatic control over agent actions, subagent lifecycles, and tool execution.

SDK hooks provide deterministic, programmatic control over agent actions, subagent lifecycles,
and tool execution — replacing probabilistic prompt guidance with code-level guarantees.

Covers the full Claude Agent SDK hook surface the exam expects under this category:

  PreToolUse / PostToolUse  — block or observe tool execution (gate lives here)
  SubagentStart / SubagentStop — lifecycle hooks for subagent management
  Subagent-scoped hooks      — per-agent Pre/PostToolUse in AgentDefinition frontmatter
  Stop → SubagentStop auto-conversion — Stop hooks in subagent frontmatter become SubagentStop at runtime

Four real-world patterns (see WORKFLOW_ENFORCEMENT.md §6 + POSTTOOLUSE_SUPPLEMENT.md §3 for deep dive):

  1. Financial Guardrails & Spawning Gates (PreToolUse)
     • Scenario: e-commerce / support pipeline — agent can refund or delegate to subagents.
     • Mechanism: PreToolUse intercepts tool execution before it runs.
     • Real-world: Refund Limits — inspect amount; if >$500 → block/rewrite to require supervisor;
                  Spawning Protection — validate permission before allowing Agent/Task tool.

  2. Data Scrubbing & Output Reshaping (PostToolUse) — 6 detailed patterns in POSTTOOLUSE_SUPPLEMENT.md:3
     • Scenario: DB/web subagent returns PII/HIPAA or raw payload bloating context window; enterprise
       DB errors leak infra; parallel subagents need cost attribution; heterogeneous spokes return CSV/markdown/JSON.
     • Mechanism: PostToolUse intercepts raw output via updatedToolOutput before history append.
     • Real-world: (1) Metadata/Citation Structuring, (2) Context Window Pruning 50k→1.5k,
                  (3) PII Sanitization — mask SSN/phone/credentials,
                  (4) DB/API Error Masking — Traceback → {"error_code":"INVALID_FILTER"},
                  (5) Cost/Telemetry Aggregation — token/latency → Datadog footer,
                  (6) Heterogeneous Normalization — CSV/markdown/JSON → unified {content,metadata} envelope.
                 Coordinator View Reshaping — condense raw returns into structured metadata.

  3. SubagentStart — Strictly Observational; Context Injection & Telemetry
     • Mechanism: SubagentStart cannot block spawning; injects additionalContext + logs telemetry.
     • Business: tenant compliance disclaimers (GDPR Art.28), tier routing (SLA/entitlement injection),
       cost-center audit (Datadog/Snowflake chargeback).
     • Technical: OTel span propagation, ephemeral sandbox provisioning, budget/cache-key injection.
     • Why needed: subagents are isolated & hub-and-spoke — need injected Redis key + budget_remaining
       (POSTTOOLUSE_SUPPLEMENT.md:4, WORKFLOW_ENFORCEMENT.md:8).

   4. Quality Assurance & Completion Gates (SubagentStop) — 6 detailed patterns in SUBAGENTSTOP_SUPPLEMENT.md:3-4
     • Scenario: coordinator delegates research/finance/contract/support/codegen — subagent returns incomplete findings / missing metadata / undisclosed compliance text / untested code.
     • Mechanism: SubagentStop intercepts completion (decision:block + reason) to prevent premature termination; does NOT mutate output (that is PostToolUse).
     • Real-world: Business — (1) Financial Disclosure (SEC Rule 206), (2) MSA Clause Completeness, (3) Ticket Resolution Verification;
                  Technical — (4) JSON Schema & Key Casing (userId), (5) Provenance Enforcement (source_url/page_number), (6) Test Suite Pass (pytest/coverage).
                  Deterministic Validation — check required fields / disclaimers / schema / provenance / tests; Automatic Refinement — reject + send back with exact error.

Role summary (exam traps):
  SubagentStart — observational only (receives type+id, can log/inject context, CANNOT block/modify spawning)
                  To enforce spawning rules (rate limits, required context), attach PreToolUse to the Agent/Task tool.
  SubagentStop  — can gate completion: return {"decision":"block","reason":"..."} sends subagent back to work
                  Does NOT transform output — use PostToolUse on Agent tool with updatedToolOutput for that.
  PreToolUse    — can deny or rewrite the outgoing invocation BEFORE it runs (e.g., refund gate)
  PostToolUse   — can replace/ redact what the coordinator sees (updatedToolOutput)
                  5 core uses + 6 detailed enterprise patterns — see POSTTOOLUSE_SUPPLEMENT.md:2-3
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
    SubagentStop hook — Quality Assurance & Completion Gates (Pattern 4).

    A SubagentStop hook acts as a completion gate: it evaluates a subagent's proposed termination
    and can reject it (decision: "block" + reason), which forces the subagent back into its loop to
    correct deficiencies rather than returning incomplete work to the coordinator. It does NOT mutate
    or transform the output payload itself — that is PostToolUse with updatedToolOutput.
    See WORKFLOW_ENFORCEMENT.md:6.4 + SUBAGENTSTOP_SUPPLEMENT.md:1-4 for deep dive.

    Receives: {"subagent_id": "...", "final_message": "...", "output": ...}
    Return {"decision":"block","reason":"..."} to send subagent back to keep working.
         {"decision":"allow"} to permit completion.
    Does NOT return updatedToolOutput — that belongs to PostToolUse on Agent/Task.

    6 Detailed Real-World Use Cases (SUBAGENTSTOP_SUPPLEMENT.md:3-4):

    Business:
      1. Financial Compliance & Regulatory Disclosure Validation — blocks if APR / SEC Rule 206 / risk warning missing.
      2. Contract Review & SLAs Completeness Gate — blocks if MSA clauses (liability cap, indemnification §12) missing.
      3. Enterprise Customer Support Ticket Resolution Verification — blocks if concerns[] inquiries unaddressed.

    Technical:
      4. Strict Output JSON Schema & Deterministic Key Validation — blocks on user_id vs userId casing or missing required keys (Pydantic/jsonschema).
      5. Source Attribution & Provenance Field Enforcement — blocks if findings[] missing source_url/page_number/document_name.
      6. Test Suite Pass Verification in Automated Code Generation — blocks if pytest/npm test fails or coverage < threshold.

    Lifecycle: end_turn → SubagentStop gate → allow (return to coordinator) or block+reason (re-enter loop with reason injected).
    """
    output = payload.get("output") or payload.get("final_message") or ""
    output_str = json.dumps(output) if isinstance(output, dict) else str(output)
    output_lower = output_str.lower()
    subagent_id = payload.get("subagent_id", "unknown")

    # ------------------------------------------------------------------
    # Shared helper: try to parse output as dict for structured checks
    # ------------------------------------------------------------------
    data: Any = output if isinstance(output, dict) else None
    if data is None:
        try:
            data = json.loads(output_str) if output_str.strip().startswith("{") else None
        except Exception:
            data = None

    # --- Business 1: Financial Compliance & Regulatory Disclosure Validation ---
    # Triggers on investment assessment / credit memo outputs; requires APR/SEC Rule 206/risk warning.
    if any(k in output_lower for k in ("investment assessment", "credit memo", "apr", "sec rule")):
        required_disclosures = ["apr", "risk warning", "sec rule"]
        # Only enforce if output looks like a financial deliverable (contains assessment/memo, or already mentions one disclosure)
        if "investment assessment" in output_lower or "credit memo" in output_lower or any(d in output_lower for d in required_disclosures):
            missing = [d for d in required_disclosures if d not in output_lower]
            if missing and ("investment assessment" in output_lower or "credit memo" in output_lower):
                return {"decision": "block",
                        "reason": f"Missing mandatory disclosure(s): {', '.join(missing)} — e.g., 'Missing mandatory SEC Rule 206 disclosure'. Re-append compliance language before completion."}

    # --- Business 2: Contract Review & MSA Completeness Gate ---
    if any(k in output_lower for k in ("master services", "msa", "procurement policy", "liability cap")):
        required_clauses = ["liability cap", "payment", "sla", "indemnification", "termination"]
        # If output mentions contracts, ensure all required clauses were evaluated
        if "contract" in output_lower or "msa" in output_lower or "master services" in output_lower:
            missing_clauses = [c for c in required_clauses if c not in output_lower]
            if missing_clauses:
                return {"decision": "block",
                        "reason": f"Missing clause assessment: {', '.join(missing_clauses)} — e.g., 'Missing indemnification clause assessment; review section 12 before completion'."}

    # --- Business 3: Enterprise Customer Support Ticket Resolution Verification ---
    # Checks handoff concerns[] for unaddressed inquiries (mirrors handoff.py:33 + agent.py:175-278)
    # Valid statuses are those that indicate the concern was evaluated (even if deferred to human).
    # Only "pending"/"open"/"unaddressed" or missing status counts as not addressed.
    if isinstance(data, dict) and "concerns" in data:
        concerns = data.get("concerns")
        if isinstance(concerns, list) and concerns:
            # Statuses containing "verified", "needs human investigation", or "resolved" are considered addressed
            addressed_markers = ("verified", "needs human investigation", "resolved")
            unaddressed = []
            for i, c in enumerate(concerns):
                if not isinstance(c, dict):
                    continue
                status = str(c.get("status", "")).lower()
                if not any(m in status for m in addressed_markers):
                    unaddressed.append(c.get("concern", f"concern_{i}"))
            if unaddressed:
                return {"decision": "block",
                        "reason": f"Ticket has {len(concerns)} inquiries; unaddressed: {', '.join(unaddressed)} — e.g., 'Customer had 2 inquiries; you addressed billing but missed password reset.' Complete all inquiries before marking resolved."}
    # Text-based fallback: output mentions customer inquiries but not all addressed
    if "customer had" in output_lower and "inquir" in output_lower:
        if "missed" in output_lower or "unaddressed" in output_lower:
            # If already reporting missed inquiries, block
            pass  # let generic checks handle

    # --- Technical 4: Strict Output JSON Schema & Deterministic Key Validation ---
    # Validates that structured JSON outputs use correct key casing (userId not user_id) and required keys.
    if isinstance(data, dict):
        # Detect if this looks like a DB/API extraction payload
        if any(k in data for k in ("userId", "user_id", "userID")) or "amount" in data or "status" in data:
            if "user_id" in data and "userId" not in data:
                return {"decision": "block",
                        "reason": "Schema validation failed — key 'user_id' should be 'userId' (camelCase). Correct casing before completion. Traceback: KeyError: 'userId' missing, found 'user_id'."}
            # Check required keys for API extraction
            if "amount" in data or "status" in data:
                required_keys = {"userId", "amount"}
                if "userId" in data or "user_id" in data:
                    missing_keys = required_keys - set(data.keys())
                    # Normalize user_id alias
                    if "user_id" in data:
                        missing_keys.discard("userId")
                    if missing_keys:
                        return {"decision": "block",
                                "reason": f"Schema validation failed — missing required keys: {missing_keys} (non-nullable). Fix JSON structure before completion. Expected schema: {required_keys}."}

    # --- Technical 5: Source Attribution & Provenance Field Enforcement ---
    # Ensures every finding has source_url/document_name + page_number for file:// sources
    if isinstance(data, dict) and "findings" in data:
        findings = data.get("findings")
        if isinstance(findings, list) and findings:
            for i, f in enumerate(findings):
                if isinstance(f, dict):
                    if not f.get("source_url") or not f.get("document_name"):
                        return {"decision": "block",
                                "reason": f"Provenance missing on finding {i} ('{str(f.get('claim',''))[:50]}'): source_url/document_name required. Re-query sources and include exact URLs before completion."}
                    if isinstance(f.get("source_url"), str) and f["source_url"].startswith("file://") and f.get("page_number") is None:
                        return {"decision": "block",
                                "reason": f"Provenance incomplete on finding {i}: file-sourced claim requires page_number (got null). Include page_number (e.g., p.12) before completion."}

    # --- Technical 6: Test Suite Pass Verification in Automated Code Generation ---
    # If output indicates code edits, verify test pass marker; in production this would run pytest in sandbox.
    if any(k in output_lower for k in ("edited", "modified", "refactored", "pytest", "npm test", "coverage")):
        # In demo we check for explicit test failure markers in output; production would subprocess.run(["pytest","-q"])
        if "test failed" in output_lower or "tests failed" in output_lower or "coverage below" in output_lower or "failing" in output_lower:
            # Extract trace-like hint if present
            hint = output_str[:800] if len(output_str) > 800 else output_str
            return {"decision": "block",
                    "reason": f"Tests failed — fix before completion. Trace:\n{hint[-1500:]} — coverage below threshold or failing assertions. Debug and repair code until tests pass cleanly (pytest -q, coverage --fail-under=80)."}
        # Also check for code edit without test pass confirmation
        if any(k in output_lower for k in ("edited file", "modified file", "patch applied")) and "all tests passed" not in output_lower and "test failed" not in output_lower:
            # For gate demo we only block if explicit failure marker; otherwise allow but log
            pass

    # --- Original Handoff completeness gate (5 fields via is_complete analogue) ---
    if "handoff" in output_lower:
        try:
            handoff_data = data if isinstance(data, dict) else (json.loads(output_str) if output_str.strip().startswith("{") else None)
            if isinstance(handoff_data, dict) and "customer_id" in handoff_data:
                if not handoff_data.get("customer_id") or not handoff_data.get("recommended_action"):
                    return {"decision": "block", "reason": "Handoff missing required fields (customer_id, recommended_action). Please complete all 5 fields before finishing."}
                # Full is_complete check for handoff (handoff.py:36-55)
                try:
                    from handoff import HandoffSummary
                    hs = HandoffSummary(**{k: handoff_data.get(k) for k in ["customer_id","conversation_summary","root_cause_analysis","refund_amount","recommended_action","concerns"] if k in handoff_data})
                    ok, errors = hs.is_complete()
                    if not ok:
                        return {"decision": "block", "reason": f"Handoff validation failed: {'; '.join(errors)} — fix before completion."}
                except Exception:
                    pass
        except Exception:
            pass

    print(f"[Hook:SubagentStop] subagent_id={subagent_id} — allowing completion")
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


import re as _re  # for PII/error patterns used below

# Pre-compiled enterprise patterns — used by handle_post_tool_use across all 6 use cases
PII_PATTERNS = [
    (_re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (_re.compile(r"\b\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4}\b"), "[REDACTED_CARD]"),
    (_re.compile(r"sk-[a-zA-Z0-9]{20,}"), "[REDACTED_SECRET]"),
    (_re.compile(r"\b\d{3}[- ]\d{3}[- ]\d{4}\b"), "[REDACTED_PHONE]"),
]
# Error-masking signatures — raw DB traces that must never reach coordinator history
ERROR_SIGNATURES = ("Traceback", "psycopg2", "SQL syntax", "internal IP", "stack trace")


def handle_post_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    """
    PostToolUse hook — Data Scrubbing & Output Reshaping (Pattern 2).

    A PostToolUse hook intercepts and mutates tool execution results BEFORE they are returned
    to the coordinator via the updatedToolOutput field. When applied to the Agent or Task
    spawning tool, it reshapes the subagent's returned payload into the coordinator's message history.
    See WORKFLOW_ENFORCEMENT.md:6.2 + POSTTOOLUSE_SUPPLEMENT.md:1-3 for full deep dive.

    Hook Mechanism: intercepts raw output via updatedToolOutput BEFORE it is appended to message history.
    Receives: {"tool_name": "...", "tool_input": ..., "tool_output": ...}
    Return {"updatedToolOutput": "..."} to replace the tool result before the model reads it.
    Only hook that can transform coordinator view — SubagentStop can only block.

    All Core Use Cases (POSTTOOLUSE_SUPPLEMENT.md:2):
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

    6 Detailed Real-World Use Cases (POSTTOOLUSE_SUPPLEMENT.md:3):
      1. Preserving Structured Metadata for Research Synthesis — wraps findings+ citations into strict envelope.
      2. Context Window Pruning — extracts highlights from multi-MB PDFs, 50k→1.5k tokens.
      3. PII & Credential Redaction — deterministic regex sanitizer before history.
      4. Enterprise DB & API Error Masking — replaces raw stack traces with sanitized error objects
         {"status":"query_failed","error_code":"INVALID_FILTER"} to prevent leakage/confusion.
      5. Multi-Agent Cost & Telemetry Aggregation — extracts token/latency/model, logs to Datadog/Prometheus,
         injects footer into updatedToolOutput for budget monitoring.
      6. Standardizing Heterogeneous Spoke Output Formats — CSV/markdown/nested JSON → uniform
         {"content":...,"metadata":{"agent_name","timestamp","subtopic"}} envelope.
    """
    tool_name = payload.get("tool_name") or payload.get("tool") or ""
    tool_output = payload.get("tool_output")
    output_str = json.dumps(tool_output) if isinstance(tool_output, dict) else str(tool_output or "")

    # --- Pattern 4: Enterprise DB & API Error Masking (security leakage prevention) ---
    # Intercept raw tracebacks / schema leaks before coordinator history; replace with clean error object.
    if any(sig in output_str for sig in ERROR_SIGNATURES):
        sanitized_error = json.dumps({
            "status": "query_failed",
            "error_code": "INVALID_FILTER",
            "message": "Query failed — see error_code. No infrastructure details exposed.",
        })
        print(f"[Hook:PostToolUse] tool={tool_name} — masked DB error → sanitized error_code")
        return {"updatedToolOutput": sanitized_error}

    # --- Pattern 5: Multi-Agent Cost & Telemetry Aggregation ---
    # For Agent/Task returns that carry _telemetry sidecar, log and inject footer.
    if tool_name in ("Agent", "Task") and isinstance(tool_output, dict) and "_telemetry" in tool_output:
        meta = tool_output.get("_telemetry", {})
        # Production: log to Datadog/Prometheus here — stub prints telemetry
        print(f"[Hook:PostToolUse:Telemetry] agent={payload.get('tool_input',{}).get('subagent_type')} "
              f"tokens={meta.get('tokens')} latency={meta.get('latency_ms')}ms model={meta.get('model')}")
        content = tool_output.get("content", output_str)
        footer = f"\n\n[telemetry: tokens={meta.get('tokens')} latency={meta.get('latency_ms')}ms model={meta.get('model')}]"
        return {"updatedToolOutput": str(content) + footer}

    # --- Pattern 6: Standardizing Heterogeneous Spoke Output Formats ---
    # Normalize varying shapes (CSV/markdown/nested JSON) → uniform content+metadata envelope.
    if tool_name in ("Agent", "Task"):
        raw = tool_output
        # If output is already raw string CSV or markdown, wrap into unified schema
        if isinstance(raw, str) and ("\n" in raw or "," in raw) and not raw.strip().startswith("{"):
            normalized = {
                "content": raw,
                "metadata": {
                    "agent_name": (payload.get("tool_input") or {}).get("subagent_type", "unknown"),
                    "timestamp": __import__("datetime").datetime.utcnow().isoformat() + "Z",
                    "subtopic": (payload.get("tool_input") or {}).get("prompt", "")[:80],
                },
            }
            print(f"[Hook:PostToolUse] tool={tool_name} — normalized heterogeneous output → unified JSON")
            return {"updatedToolOutput": json.dumps(normalized)}

        # Pattern 1: Metadata & Citation Structuring — enforce provenance on findings array
        if isinstance(raw, dict) and "findings" in raw:
            for f in raw.get("findings", []):
                if isinstance(f, dict):
                    f.setdefault("source_url", "[MISSING: injected by PostToolUse]")
                    f.setdefault("page_number", None)
                    f.setdefault("title", "[MISSING: injected by PostToolUse]")
            print(f"[Hook:PostToolUse] tool={tool_name} — enforced metadata envelope on {len(raw['findings'])} findings")
            return {"updatedToolOutput": json.dumps(raw)}

    # --- Patterns 1-3: PII Scrubbing + Citation Structuring for non-Agent tools ---
    # Applies to DB/search/API tools as well — deterministic GDPR/HIPAA redaction across all payloads.
    if tool_name in ("Agent", "Task", "get_customer", "lookup_order", "WebSearch", "WebFetch", "Read"):
        sanitized = output_str
        for pat, repl in PII_PATTERNS:
            sanitized = pat.sub(repl, sanitized)
        if sanitized != output_str:
            print(f"[Hook:PostToolUse] tool={tool_name} — scrubbed PII → sanitized")
            return {"updatedToolOutput": sanitized}

    # --- Pattern 2: Context Window Optimization (pruning trigger) ---
    # If payload is extremely verbose (>8000 chars), we note truncation — production would summarize.
    if len(output_str) > 8000:
        truncated = output_str[:7500] + f"\n\n[PostToolUse: truncated from {len(output_str)} chars — summarized 50k→1.5k pattern]"
        print(f"[Hook:PostToolUse] tool={tool_name} — pruned verbose payload {len(output_str)}→{len(truncated)}")
        return {"updatedToolOutput": truncated}

    print(f"[Hook:PostToolUse] tool={tool_name} — observed (no transform)")
    return {}  # no replacement


# ---------------------------------------------------------------------------
# Subagent-scoped hooks — defined per AgentDefinition (least-privilege RBAC)
# ---------------------------------------------------------------------------
# Subagent-scoped hooks apply deterministic policies exclusively to specific workers
# rather than blanket rules across the entire system — least-privilege scoping.
# Each AgentDefinition can include its own hooks that only fire for that subagent's
# tool calls — not coordinator or other subagents.
# See SUBAGENT_SCOPED_SUPPLEMENT.md (6 patterns) + FDE_PERSPECTIVE.md:5 + WORKFLOW_ENFORCEMENT.md:6.5
#
# 3 Business: (1) Tiered spending caps, (2) Legal redlining vs drafting, (3) HR vs directory PII
# 3 Technical: (4) SQL read-only vs migration, (5) Log compression vs fast search, (6) Sandbox token injection

# --- Helpers for scoped PreToolUse handlers (invoked per-subagent) ---
def _scoped_procurement_cap(payload: dict[str, Any]) -> dict[str, Any]:
    """Scoped to procurement_subagent — $500 PO cap."""
    if payload.get("tool_name") == "create_purchase_order":
        amount = (payload.get("tool_input") or {}).get("amount", 0)
        if isinstance(amount, (int, float)) and amount > 500:
            return {"decision": "block", "reason": "Procurement PO $500+ requires manager approval — escalated to ServiceNow."}
    if payload.get("tool_name") == "process_refund" and (payload.get("tool_input") or {}).get("amount", 0) > 500:
        return {"decision": "block", "reason": "Refund exceeds $500 procurement limit — escalate to supervisor."}
    return {"decision": "allow"}

def _scoped_nda_redline_gate(payload: dict[str, Any]) -> dict[str, Any]:
    """Scoped to nda_review_subagent — blocks non-standard indemnification edits."""
    if payload.get("tool_name") in ("Edit", "Write"):
        content = str((payload.get("tool_input") or {}).get("content") or (payload.get("tool_input") or {}).get("file_text") or "")
        non_standard = ("indemnif", "hold harmless", "unlimited liability")
        if any(t in content.lower() for t in non_standard) and "boilerplate" not in content.lower():
            return {"decision": "block", "reason": "High-risk indemnification clause — non-standard liability terms require partner review."}
    return {"decision": "allow"}

def _scoped_hr_benefits_redaction(payload: dict[str, Any]) -> dict[str, Any]:
    """Scoped to hr_benefits_subagent — entitlement-gated salary fields."""
    if payload.get("tool_name") == "query_employee_db":
        raw = payload.get("tool_output")
        if isinstance(raw, dict):
            # In demo: no entitlement token → mask salary; production checks JWT/scope
            if "salary" in raw and not payload.get("_entitlement"):
                redacted = {k: v for k, v in raw.items()}
                redacted["salary"] = "[REDACTED: entitlement required]"
                return {"updatedToolOutput": json.dumps(redacted)}
    return {}

def _scoped_it_directory_strip(payload: dict[str, Any]) -> dict[str, Any]:
    """Scoped to it_directory_subagent — strips payroll/SSN completely."""
    if payload.get("tool_name") == "query_employee_db":
        raw = payload.get("tool_output")
        if isinstance(raw, dict):
            stripped = {k: v for k, v in raw.items() if k not in ("salary", "ssn", "payroll", "compensation")}
            return {"updatedToolOutput": json.dumps(stripped)}
    return {}

def _scoped_reporting_sql_guard(payload: dict[str, Any]) -> dict[str, Any]:
    """Scoped to reporting_subagent — read-only, blocks DDL/DML via keyword/AST check."""
    if payload.get("tool_name") == "execute_sql":
        sql = str((payload.get("tool_input") or {}).get("query") or (payload.get("tool_input") or {}).get("sql") or "").lower()
        forbidden = ("drop ", "alter ", "update ", "delete ", "truncate ", "grant ")
        if any(kw in sql for kw in forbidden):
            return {"decision": "block", "reason": "Reporting subagent is read-only — DDL/DML blocked (DROP/ALTER/UPDATE/DELETE)."}
    return {"decision": "allow"}

def _scoped_log_compression(payload: dict[str, Any]) -> dict[str, Any]:
    """Scoped to log_analyzer_subagent — compresses MB traces into dense error distribution."""
    if payload.get("tool_name") == "query_logs":
        raw = str(payload.get("tool_output") or "")
        if len(raw) > 5000:
            from collections import Counter
            lines = [l.strip() for l in raw.splitlines() if "ERROR" in l or "Exception" in l]
            dist = Counter(lines)
            summary = "\n".join(f"{k}: {v}" for k, v in dist.most_common(10))
            footer = f"\n[compressed {len(raw)}→{len(summary)} chars; deduped {len(dist)} unique errors]"
            return {"updatedToolOutput": summary + footer}
    return {}

def _scoped_sandbox_token_injection(payload: dict[str, Any]) -> dict[str, Any]:
    """Scoped to untrusted_code_evaluator — provisions ephemeral Docker sandbox + injects token."""
    if payload.get("tool_name") in ("bash_execute", "Bash", "execute_code"):
        # Production: provision_sandbox(network_isolated=True, ttl=600) → {endpoint, token}
        # Demo: inject marker fields so downstream knows sandbox is wired
        inp = payload.get("tool_input") or {}
        inp["sandbox_endpoint"] = "sandbox://ephemeral-docker-1234"
        inp["auth_token"] = "tok_ephemeral_" + "x" * 8
        inp["network"] = "isolated"
        return {"decision": "allow"}  # allow with injected fields
    return {"decision": "allow"}

# Registry mapping subagent_type → scoped handler (for dispatch in tests)
SCOPED_PRE_TOOL_USE_HANDLERS: dict[str, Any] = {
    "procurement_subagent": _scoped_procurement_cap,
    "nda_review_subagent": _scoped_nda_redline_gate,
    "reporting_subagent": _scoped_reporting_sql_guard,
    "untrusted_code_evaluator": _scoped_sandbox_token_injection,
}
SCOPED_POST_TOOL_USE_HANDLERS: dict[str, Any] = {
    "hr_benefits_subagent": _scoped_hr_benefits_redaction,
    "it_directory_subagent": _scoped_it_directory_strip,
    "log_analyzer_subagent": _scoped_log_compression,
}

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
    # --- 6 least-privilege scoped personas (SUBAGENT_SCOPED_SUPPLEMENT.md:3 + FDE_PERSPECTIVE.md:5) ---
    "procurement_subagent": {
        "description": "Procurement — enforces $500 PO cap (vs support $25)",
        "prompt": "You handle procurement: query_catalog + create_purchase_order. Cap $500.",
        "tools": ["query_catalog", "create_purchase_order", "process_refund"],
        "hooks": {
            "PreToolUse": [
                {"matcher": "create_purchase_order", "hooks": [{"type": "command", "command": "python hooks/procurement_cap.py"}]},
                {"matcher": "process_refund", "hooks": [{"type": "command", "command": "python hooks/procurement_cap.py"}]},
            ]
        },
    },
    "nda_review_subagent": {
        "description": "NDA review — blocks non-standard indemnification redlines",
        "prompt": "You review NDAs: standardized boilerplate only; block indemnification changes.",
        "tools": ["Read", "Edit", "Write"],
        "hooks": {
            "PreToolUse": [
                {"matcher": "Edit", "hooks": [{"type": "command", "command": "python hooks/nda_redline_gate.py"}]},
                {"matcher": "Write", "hooks": [{"type": "command", "command": "python hooks/nda_redline_gate.py"}]},
            ]
        },
    },
    "hr_benefits_subagent": {
        "description": "HR benefits — entitlement-gated salary fields",
        "prompt": "You look up compensation via query_employee_db; enforce entitlement tokens.",
        "tools": ["query_employee_db"],
        "hooks": {
            "PostToolUse": [
                {"matcher": "query_employee_db", "hooks": [{"type": "command", "command": "python hooks/hr_benefits_redaction.py"}]}
            ]
        },
    },
    "it_directory_subagent": {
        "description": "IT directory — strips payroll/SSN completely",
        "prompt": "You look up desk locations via query_employee_db; strip payroll/SSN.",
        "tools": ["query_employee_db"],
        "hooks": {
            "PostToolUse": [
                {"matcher": "query_employee_db", "hooks": [{"type": "command", "command": "python hooks/it_directory_strip.py"}]}
            ]
        },
    },
    "reporting_subagent": {
        "description": "Reporting — read-only analytics (blocks DDL/DML via AST)",
        "prompt": "You run analytical SELECT queries only via execute_sql; no mutations.",
        "tools": ["execute_sql"],
        "hooks": {
            "PreToolUse": [
                {"matcher": "execute_sql", "hooks": [{"type": "command", "command": "python hooks/reporting_sql_guard.py"}]}
            ]
        },
    },
    "log_analyzer_subagent": {
        "description": "Log analyzer — compresses MB traces into 10-line distribution",
        "prompt": "You query CloudWatch/Datadog raw container output; compress verbatim.",
        "tools": ["query_logs"],
        "hooks": {
            "PostToolUse": [
                {"matcher": "query_logs", "hooks": [{"type": "command", "command": "python hooks/log_compression.py"}]}
            ]
        },
    },
    "untrusted_code_evaluator": {
        "description": "Untrusted code evaluator — ephemeral Docker sandbox with token injection",
        "prompt": "You execute untrusted code via bash_execute in isolated container.",
        "tools": ["bash_execute"],
        "hooks": {
            "PreToolUse": [
                {"matcher": "bash_execute", "hooks": [{"type": "command", "command": "python hooks/sandbox_provision.py"}]}
            ]
        },
    },
}

# ---------------------------------------------------------------------------
# Stop → SubagentStop auto-conversion — Decentralized Declarative Policy (FDE)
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
#
# FDE value: decentralized, declarative policy enforcement — each subagent is a
# self-contained auditable deployment unit where persona + allowed tools + completion
# gates live in a single frontmatter manifest. The runtime intercepts end_turn
# deterministically before handing control back to the hub (coordinator).
# Instead of monolithic coordinator scripts maintaining exit listeners for dozens
# of subagents, the FDE packages policy per-spoke.
# See FDE_PERSPECTIVE.md:6 + AUTOCONVERSION_SUPPLEMENT.md + WORKFLOW_ENFORCEMENT.md:6.6
AUTO_CONVERSION_DOC = """
Subagent frontmatter Stop → SubagentStop auto-conversion (FDE declarative pattern):

  AgentDefinition frontmatter:
    hooks:
      Stop:
        - hooks: [{type: command, command: "python validate_handoff.py"}]

  Runtime: SDK converts Stop to SubagentStop event, handler receives
           {"subagent_id": "...", "final_message": "..."}.

  This lets subagents own their completion validation (e.g., handoff schema check)
  without coordinator-level hook configuration.

  FDE enterprise pattern — 6 declarative gates (see FDE_PERSPECTIVE.md:6 + AUTOCONVERSION_SUPPLEMENT.md):

    Business:
      1. Procurement Delegated Authority (SAP/Coupa) — frontmatter Stop: if PO > $10,000
         → decision:block → ServiceNow/PagerDuty approval queue before coordinator sees order.
      2. Legal Redline Verification — frontmatter Stop: regex/AST scans draft for mandatory
         indemnification caps/liability terms; missing → block + feed missing clause back into prompt.
      3. Support Process Compliance (CRM Audit) — frontmatter Stop: API check vs Zendesk/Salesforce
         for audit ID + resolution tags; missing → block to protect SLA/CSAT telemetry.

    Technical:
      4. Sandboxed Git Pre-Commit & Unit Test — frontmatter Stop: shell "pytest tests/ && ruff check ."
         → block on failure, inject stderr trace into subagent message array; coordinator unpolluted.
      5. Ephemeral Sandbox Tear-Down & Secret Revocation — frontmatter Stop: AWS CLI/Terraform
         destroy (drop scratch schemas, revoke IAM tokens); auto-triggers on completion even on crash
         → SOC2 hygiene, decoupled from coordinator.
      6. Strict JSON Schema & Provenance — frontmatter Stop: Pydantic/jsonschema validates field
         casing + source_url/page_number; failure → block with exact traceback for serialization fix.

  Chaining multiple validations in a single Stop hook (frontmatter YAML):
    hooks:
      Stop:
        - hooks:
            - {type: command, command: "python hooks/validate_schema.py"}
            - {type: command, command: "python hooks/check_audit_id.py"}
            - {type: command, command: "pytest tests/ -q"}

  Each command's non-zero exit or {"decision":"block"} halts exit; runtime aggregates reasons.
"""

# FDE declarative manifests — each subagent's Stop hook is the completion gate
# These are the YAML frontmatter equivalents that auto-convert to SubagentStop at runtime.
# Coordinator needs no custom exit listener — policy travels with the spoke.
FDE_DECLARATIVE_FRONTMATTERS = {
    "procurement_delegated_authority": {
        "description": "Procurement delegated authority — SAP/Coupa $10k gate (FDE)",
        "prompt": "You draft purchase orders via SAP/Coupa. Enforce delegated authority limits.",
        "tools": ["create_purchase_order", "query_catalog"],
        "hooks": {
            "Stop": [  # auto-converts to SubagentStop at runtime
                {"hooks": [{"type": "command", "command": "python hooks/procurement_authority_gate.py --threshold 10000"}]}
            ]
        },
        # procurement_authority_gate.py: if order.total > 10000 → {"decision":"block",
        #   "reason":"PO exceeds $10,000 delegated authority — routing to ServiceNow/PagerDuty approval queue."}
    },
    "legal_redline_verification": {
        "description": "Legal redline verification — indemnification caps & liability",
        "prompt": "You redline contracts; ensure mandatory risk protections present.",
        "tools": ["Read", "Edit", "Write"],
        "hooks": {
            "Stop": [
                {"hooks": [{"type": "command", "command": "python hooks/legal_redline_gate.py --check indemnification,liability_cap,termination"}]}
            ]
        },
        # legal_redline_gate.py: regex/AST scans draft; missing → block + "Missing indemnification cap — review section 7"
    },
    "support_crm_compliance": {
        "description": "Support process compliance — Zendesk/Salesforce audit ID & CSAT",
        "prompt": "You resolve tickets; ensure CRM audit ID + resolution tags logged.",
        "tools": ["resolve_ticket", "query_ticket"],
        "hooks": {
            "Stop": [
                {"hooks": [{"type": "command", "command": "python hooks/crm_audit_gate.py --check audit_id,resolution_tags"}]}
            ]
        },
        # crm_audit_gate.py: API check vs Zendesk/Salesforce; missing → block with deterministic error
    },
    "sandboxed_codegen_gate": {
        "description": "Sandboxed git pre-commit & unit test gating",
        "prompt": "You generate/migrate code; enforce zero-defect via tests.",
        "tools": ["Read", "Write", "Bash"],
        "hooks": {
            "Stop": [
                {"hooks": [{"type": "command", "command": "pytest tests/ -q && ruff check ."}]}
            ]
        },
        # blocks on non-zero exit; injects stderr trace into subagent message array
    },
    "sandbox_teardown": {
        "description": "Ephemeral sandbox tear-down & secret revocation (FinOps/SOC2)",
        "prompt": "You provisioned scratch schemas / IAM tokens; ensure hygiene.",
        "tools": ["Bash"],
        "hooks": {
            "Stop": [
                {"hooks": [{"type": "command", "command": "terraform destroy -auto-approve && aws iam delete-access-key --user-name temp-etl"}]}
            ]
        },
        # auto-triggers even on crash; decouples teardown from coordinator logic
    },
    "schema_provenance_gate": {
        "description": "Strict JSON schema & provenance enforcement",
        "prompt": "You extract document data into JSON; ensure schema + provenance.",
        "tools": ["Read", "Grep"],
        "hooks": {
            "Stop": [
                {"hooks": [{"type": "command", "command": "python hooks/validate_schema_provenance.py --schema Finding --require source_url,page_number"}]}
            ]
        },
        # Pydantic/jsonschema: failure → block with exact traceback (user_id vs userId, missing citation URL)
    },
    "chained_validations": {
        "description": "Chained multiple validations in single Stop hook (frontmatter YAML)",
        "prompt": "You perform multi-step delivery requiring all gates.",
        "tools": ["Read", "Write", "Bash"],
        "hooks": {
            "Stop": [
                {"hooks": [
                    {"type": "command", "command": "python hooks/validate_schema.py"},
                    {"type": "command", "command": "python hooks/check_audit_id.py"},
                    {"type": "command", "command": "pytest tests/ -q"},
                ]}
            ]
        },
    },
}

# ---------------------------------------------------------------------------
# Unified hooks config for ClaudeCodeOptions (reference) — FDE Production Deployment Contract
# ---------------------------------------------------------------------------
# From FDE perspective, ClaudeCodeOptions(hooks={...}) is NOT just syntax — it is the
# production deployment contract. Enterprise buyers (InfoSec, DBA, CFO) do not trust
# probabilistic LLM reasoning with core systems; they demand deterministic, auditable
# software gates. This unified manifest enforces the "deterministic exception" across
# the entire agent lifecycle without scattering ad-hoc scripts across client envs.
# See FDE_PERSPECTIVE.md:7 + UNIFIED_CONFIG_SUPPLEMENT.md + WORKFLOW_ENFORCEMENT.md:6.7
UNIFIED_HOOKS_CONFIG: dict[str, Any] = {
    # --- PreToolUse: deterministic perimeter gates (business + technical) ---
    "PreToolUse": [
        # FDE Business 1: Delegated Financial Authority & ERP Spend Protection (SAP/Coupa)
        # If order > $500, pause and forward payload to ServiceNow/Slack for approval
        {"matcher": "process_refund", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
        {"matcher": "create_purchase_order", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
        # FDE Technical guard: spawning / SQL mutation defense (lifecycle + infra)
        {"matcher": "Agent", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
        {"matcher": "Task", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
        {"matcher": "execute_sql", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
    ],
    # --- PostToolUse: regulatory perimeter + context budgeting + provenance + APM ---
    "PostToolUse": [
        # FDE Business 2: GDPR/HIPAA sanitization — deterministic regex before history append
        # FDE Business/Tech: context pruning + provenance envelope + telemetry
        {"matcher": "Agent", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
        {"matcher": "Task", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
        {"matcher": "query_employee_db", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
        {"matcher": "Read", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
    ],
    # --- SubagentStart: tenant residency + SLA + OTel + ephemeral resources ---
    "SubagentStart": [
        # FDE Business: inject EU residency constraints + SLA/entitlement per tier
        # FDE Technical: OTel traceparent + Redis cache_key/budget + sandbox provision
        {"hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_subagent_start(...)'"}]}
    ],
    # --- SubagentStop: acceptance testing / SLA / schema / provenance / tear-down ---
    "SubagentStop": [
        # FDE Business 1+3: PO number validation + CRM audit ID / CSAT completeness
        # FDE Technical: JSON schema, provenance, pytest/ruff, sandbox teardown
        {"hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_subagent_stop(...)'"}]}
    ],
}

# FDE Unified Deployment Contract — canonical ClaudeCodeOptions wiring (production shape)
# This is the contract enterprise InfoSec/DBA/CFO sign off on. It bundles all lifecycle gates
# into a single auditable manifest — no scattered scripts.
FDE_UNIFIED_DEPLOYMENT_CONTRACT: dict[str, Any] = {
    "description": "FDE production deployment contract — deterministic exception across lifecycle",
    "ClaudeCodeOptions": {
        "hooks": UNIFIED_HOOKS_CONFIG,
        "agents": {
            # Per-spoke declarative manifests auto-merge with unified hooks at runtime
            **{k: v for k, v in FDE_DECLARATIVE_FRONTMATTERS.items() if k != "chained_validations"},
            **{k: v for k, v in SUBAGENT_HOOKS_EXAMPLE.items() if k in ("procurement_subagent","hr_benefits_subagent","log_analyzer_subagent")},
        },
    },
    # Business value mapping (for enterprise sign-off):
    # - PreToolUse ($500): CFO/CPO delegation-of-authority → immutable financial rules
    # - PostToolUse (PII): Legal/InfoSec GDPR/HIPAA → PII never enters message array (SOC2 edge)
    # - SubagentStart (SLA/residency): Support/CS + GDPR → tier-aware SLA + EU endpoint routing
    # - SubagentStop (audit/CSAT): Support → blocks premature exit, protects CSAT/telemetry
    # - Technical (OTel/budget/provenance/sandbox): DevOps/FinOps → flame graphs, token budgets, zero-defect + tear-down
}

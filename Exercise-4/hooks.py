"""
Exercise-4 — Agent SDK Hooks for Normalisation and Policy Enforcement

Two hook directions with opposite guarantees:

  PostToolUse (after execution, data normalisation)
    Receives tool result, returns transformed version via updatedToolOutput
    Correct for: normalising heterogeneous data BEFORE model processes it
    Exam tests: PostToolUse transforms after execution, not before

  PreToolUse (before execution, policy enforcement)
    Receives tool name + input, returns allow or block
    Correct for: threshold & prerequisite gates BEFORE tool executes
    Exam tests: PreToolUse blocks before execution; PostToolUse cannot block
                (by then action already occurred)

Covers distinction + deterministic guarantees + heterogeneous normalisation +
threshold + prerequisite enforcement + decision framework (hooks 100%, prompts prefs).

See Exercise-3/hooks.py for enterprise patterns (PII, OTel, sandboxes);
this exercise isolates the minimal normalisation + policy core.

JS starter-code equivalents are in docstrings where applicable.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from gate import session

# ---------------------------------------------------------------------------
# PostToolUse — heterogeneous normalisation (after execution)
# ---------------------------------------------------------------------------

# Normalise dates: Unix epoch seconds → ISO 8601
# Detect by: typeof created_at === "number" (JS) / isinstance(int) (Python)
# See spec starter: if (typeof result.created_at === "number") → new Date(...*1000).toISOString()

# Normalise dates: DD/MM/YYYY → ISO 8601
# Detect by: /^\d{2}\/\d{2}\/\d{4}$/ regex
# See spec starter: if (match DD/MM/YYYY) → new Date(`${year}-${month}-${day}`).toISOString()

# Normalise status: numeric → English, single-char → English
# See spec starter: statusMap { "200":"active", "404":"not_found", "S":"shipped", "P":"pending" }

STATUS_MAP: dict[str, str] = {
    # Numeric codes (Tool A)
    "200": "active",
    "404": "not_found",
    "500": "error",
    # Single-char codes (Tool C)
    "S": "shipped",
    "P": "pending",
    "A": "active",
    "X": "not_found",
    "E": "error",
    # Pass-through canonical English (Tool B) — mapped to lower-case canonical
    "active": "active",
    "pending": "pending",
    "shipped": "shipped",
    "not_found": "not_found",
    "error": "error",
    # Additional exam variants
    "OK": "active",
    "NOK": "error",
}

DD_MM_YYYY_RE = re.compile(r"^\d{2}/\d{2}/\d{4}$")

def _normalise_date(value: Any) -> tuple[Any, bool]:
    """Normalise a single date value to ISO 8601; returns (normalised, was_transformed)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Epoch seconds → ISO 8601 (preserve ms)
        try:
            dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
            return dt.isoformat().replace("+00:00", "Z"), True
        except Exception:
            return value, False
    if isinstance(value, str) and DD_MM_YYYY_RE.match(value.strip()):
        # DD/MM/YYYY → ISO 8601 (noon UTC, deterministic)
        try:
            day, month, year = value.strip().split("/")
            dt = datetime(int(year), int(month), int(day), 12, 0, 0, tzinfo=timezone.utc)
            return dt.isoformat().replace("+00:00", "Z"), True
        except Exception:
            return value, False
    # Already ISO 8601 or other string → normalise to canonical ISO with Z if parseable
    if isinstance(value, str) and "T" in value:
        # Ensure canonical Z form
        try:
            # Handle "2024-03-15T12:00:00Z" and "2024-03-15T12:00:00.000Z"
            cleaned = value.strip().replace("Z", "+00:00")
            dt = datetime.fromisoformat(cleaned)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), False
        except Exception:
            return value, False
    return value, False

def _normalise_status(value: Any) -> tuple[Any, bool]:
    """Normalise status code to human-readable English."""
    key = str(value).strip()
    # Direct map
    if key in STATUS_MAP:
        canonical = STATUS_MAP[key]
        # Preserve case-insensitive match for numeric codes already canonical
        return canonical, (canonical != key or key in ("200","404","500","S","P","A","X","E"))
    # Numeric string not in map → keep as-is but lowercase if needed
    lower = key.lower()
    if lower in STATUS_MAP:
        return STATUS_MAP[lower], True
    return value, False

def handle_post_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    """
    PostToolUse hook — normalises dates to ISO 8601 + status to English BEFORE model sees result.

    Receives: {"tool_name": "...", "tool_input": {...}, "tool_output": {...}}
    Returns: {"updatedToolOutput": {...}} (replaces tool result) or {} (no change)

    JS starter equivalent:
      const postToolUseHook = (toolName, result) => {
        const normalised = { ...result };
        if (typeof result.created_at === "number")
          normalised.created_at = new Date(result.created_at * 1000).toISOString(); // 1710504000 → "2024-03-15T12:00:00.000Z"
        else if (result.created_at.match(/^\d{2}\/\d{2}\/\d{4}$/))
          normalised.created_at = new Date(...).toISOString(); // "15/03/2024" → "2024-03-15T12:00:00.000Z"
        statusMap[result.status] → normalised.status
        return normalised;
      }

    Deterministic guarantee: model NEVER sees raw chaos formats — no day/month confusion,
    no P vs processed ambiguity, no timestamp misinterpretation.
    """
    tool_name = payload.get("tool_name") or payload.get("tool") or ""
    tool_output = payload.get("tool_output")

    if not isinstance(tool_output, dict):
        return {}

    normalised = dict(tool_output)
    changed = False

    # Normalise any date field — created_at is primary, but also handle date/timestamp generically
    for date_key in ("created_at", "date", "timestamp", "updated_at"):
        if date_key in normalised:
            new_val, did = _normalise_date(normalised[date_key])
            if did or new_val != normalised[date_key]:
                normalised[date_key] = new_val
                changed = True

    # Normalise status field
    if "status" in normalised:
        new_status, did = _normalise_status(normalised["status"])
        if did or new_status != normalised["status"]:
            normalised["status"] = new_status
            changed = True

    # Record AML pass for prerequisite gate (see gate.session)
    # PostToolUse on aml_check is the correct place to record result — after execution, before next PreToolUse check
    if tool_name == "aml_check" and isinstance(normalised.get("status"), str):
        if normalised["status"] == "pass" or tool_output.get("status") == "pass":
            cid = str(normalised.get("customer_id") or payload.get("tool_input", {}).get("customer_id") or "")
            check_id = str(normalised.get("check_id") or "")
            session.record_aml_pass(cid, check_id)

    if changed:
        print(f"[Hook:PostToolUse] tool={tool_name} — normalised → ISO 8601 + English status")
        return {"updatedToolOutput": json.dumps(normalised) if isinstance(normalised, dict) else normalised,
                "_normalised_dict": normalised}  # _normalised_dict for local dispatch (stripped before SDK send)
    return {}

# ---------------------------------------------------------------------------
# PreToolUse — threshold gate ($500) + prerequisite gate (AML)
# ---------------------------------------------------------------------------

REFUND_THRESHOLD = 500.0

def handle_pre_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    """
    PreToolUse hook — policy enforcement BEFORE execution (only correct direction for blocking).

    JS starter equivalents:
      const toolCallInterceptor = (toolName, input) => {
        if (toolName === "process_refund" && input.amount > 500)
          return { blocked: true, message: "Refund exceeds $500..." };
        return { blocked: false };
      };
      const amlInterceptor = (toolName, input) => {
        if (toolName === "transfer_funds" && !amlState.passed)
          return { blocked: true, message: "COMPLIANCE BLOCK: ..." };
        return { blocked: false };
      };

    Returns SDK shape: {"decision":"allow"} or {"decision":"block","reason":"..."}

    Exam warning: PostToolUse CANNOT block — by then tool already executed.
                 PreToolUse is the only correct direction for policy enforcement.
    """
    tool_name = payload.get("tool_name") or payload.get("tool") or ""
    tool_input = payload.get("tool_input") or payload.get("input") or {}

    # --- Threshold-based gate: process_refund > $500 → human escalation ---
    if tool_name == "process_refund":
        try:
            amount = float(tool_input.get("amount", 0))
        except Exception:
            amount = 0
        if amount > REFUND_THRESHOLD:
            esc_id = f"ESC-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
            session.refund_escalations.append({"tool": tool_name, "amount": amount, "escalation_id": esc_id})
            session.tool_call_log.append({"tool": tool_name, "input": tool_input, "blocked": True, "reason": "threshold $500"})
            return {
                "decision": "block",
                "reason": f"Refund exceeds ${REFUND_THRESHOLD:.0f} threshold. Redirecting to human escalation queue. Reference: {esc_id}",
                "blocked": True,  # compat with starter-code shape
                "message": f"Refund exceeds ${REFUND_THRESHOLD:.0f} threshold. Redirecting to human escalation queue. Reference: {esc_id}",
            }

    # --- Prerequisite-based gate: transfer_funds requires prior passing aml_check ---
    if tool_name == "transfer_funds":
        if not session.is_aml_verified():
            session.tool_call_log.append({"tool": tool_name, "input": tool_input, "blocked": True, "reason": "AML prerequisite missing"})
            return {
                "decision": "block",
                "reason": "COMPLIANCE BLOCK: International transfer requires AML verification. Run aml_check first and obtain pass result.",
                "blocked": True,
                "message": "COMPLIANCE BLOCK: International transfer requires AML verification. Run aml_check first.",
            }
        # Optional: enforce customer_id consistency if provided
        # (in this exercise transfer_funds has no customer_id — gate checks session-level pass)

    # aml_check itself is always allowed — PostToolUse records its result
    return {"decision": "allow", "blocked": False}

# ---------------------------------------------------------------------------
# Unified hooks config for ClaudeCodeOptions (reference)
# See Exercise-3/hooks.py:UNIFIED_HOOKS_CONFIG + FDE_PERSPECTIVE.md:7 pattern
# ---------------------------------------------------------------------------

UNIFIED_HOOKS_CONFIG: dict[str, Any] = {
    "PreToolUse": [
        {"matcher": "process_refund", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
        {"matcher": "transfer_funds", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_pre_tool_use(...)'"}]},
    ],
    "PostToolUse": [
        {"matcher": "tool_a_lookup", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
        {"matcher": "tool_b_lookup", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
        {"matcher": "tool_c_lookup", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
        {"matcher": "aml_check", "hooks": [{"type": "command", "command": "python -c 'import hooks; hooks.handle_post_tool_use(...)'"}]},
    ],
}

FDE_UNIFIED_DEPLOYMENT_CONTRACT: dict[str, Any] = {
    "description": "Exercise-4 deployment contract — normalisation + policy enforcement",
    "ClaudeCodeOptions": {"hooks": UNIFIED_HOOKS_CONFIG},
    # Decision framework:
    #   PostToolUse: 100% schema canonicalisation (dates + statuses) — prompts cannot guarantee
    #   PreToolUse:  100% compliance (refund threshold, AML) — 95% prompt vs 0% with hook
    #   Prompts:     preferences (tone, ordering) — ~92% sufficient, not for 100% requirements
}

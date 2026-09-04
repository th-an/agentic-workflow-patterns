"""
Exercise-4 — Agent SDK Hooks for Normalisation and Policy Enforcement

Three MCP tools returning heterogeneous formats (data chaos) + three policy tools.
Mirrors the exam's data-format-chaos scenario.

Tool A: Unix timestamps (epoch seconds) + numeric status codes (200/404/500)
Tool B: ISO 8601 dates + string statuses ("active","pending","shipped")
Tool C: DD/MM/YYYY dates + single-character codes ("S","P","A")

Policy tools:
  aml_check        — prerequisite for transfer_funds (compliance, 100% required)
  transfer_funds   — blocked until aml_check passes (prerequisite gate)
  process_refund   — blocked when amount > $500 (threshold gate → human escalation)

PostToolUse normalises chaos formats → canonical (ISO 8601 + English statuses)
before the model sees them; PreToolUse enforces deterministic policy before execution.
"""
from __future__ import annotations

import json
import re
from typing import Any

# ---------------------------------------------------------------------------
# Raw chaos handlers — each returns date + status in its own convention
# ---------------------------------------------------------------------------

# Starter-code equivalent (JS) → Python:
# function toolAHandler() { return { customer_id: "C-001", created_at: 1710489600, status: 200 }; }

def tool_a_handler(customer_id: str = "C-001") -> dict[str, Any]:
    """Tool A — epoch seconds + numeric codes (e.g. CRM-A)."""
    return {
        "source": "ToolA",
        "customer_id": customer_id,
        "created_at": 1710504000,  # 2024-03-15T12:00:00Z — epoch seconds
        "status": 200,             # 200=active, 404=not_found, 500=error
        "amount": 1299,
        "note": "CRM-A legacy numeric format",
    }

def tool_b_handler(order_id: str = "ORD-42") -> dict[str, Any]:
    """Tool B — ISO 8601 + English strings (already canonical, e.g. Orders API)."""
    return {
        "source": "ToolB",
        "order_id": order_id,
        "created_at": "2024-03-15T12:00:00Z",
        "status": "active",        # active|pending|shipped|not_found
        "amount": 249.99,
    }

def tool_c_handler(shipment_id: str = "SHP-7") -> dict[str, Any]:
    """Tool C — DD/MM/YYYY + single-character codes (e.g. Logistics)."""
    return {
        "source": "ToolC",
        "shipment_id": shipment_id,
        "created_at": "15/03/2024",  # DD/MM/YYYY — ambiguous to LLM
        "status": "S",               # S=shipped, P=pending, A=active, X=not_found
        "carrier": "DHL",
    }

# ---------------------------------------------------------------------------
# Policy tool impls (real effects — only reached if PreToolUse allows)
# ---------------------------------------------------------------------------

def _process_refund_impl(customer_id: str, amount: float) -> dict[str, Any]:
    """Real refund — only called after PreToolUse allows (amount ≤ $500)."""
    return {
        "status": "refunded",
        "customer_id": customer_id,
        "amount": amount,
        "refund_id": f"REF-{customer_id}-{int(amount*100)}",
        "message": f"Refund of ${amount:.2f} processed for {customer_id}",
    }

def aml_check_impl(customer_id: str) -> dict[str, Any]:
    """Mock AML check — returns pass/fail. PostToolUse records pass into session."""
    # In exam: 95% prompt compliance vs 100% hook enforcement — hook deterministically gates transfer
    return {
        "customer_id": customer_id,
        "status": "pass",          # pass | fail | pending
        "check_id": f"AML-{customer_id}-20240315",
        "created_at": 1710504000,  # deliberately chaos format (epoch) — also normalised by PostToolUse → ISO
        "message": "AML verification passed",
    }

def transfer_funds_impl(to: str, amount: float) -> dict[str, Any]:
    """Real transfer — only called after aml_check passed."""
    return {
        "status": "transferred",
        "to": to,
        "amount": amount,
        "transfer_id": f"XFER-{to}-{int(amount)}",
        "message": f"Transferred ${amount:.2f} to {to}",
    }

# ---------------------------------------------------------------------------
# JSON Schema tool definitions (for Messages API / ClaudeCodeOptions)
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "name": "tool_a_lookup",
        "description": "Look up customer via legacy CRM-A (epoch + numeric codes).",
        "input_schema": {
            "type": "object",
            "properties": {"customer_id": {"type": "string"}},
            "required": ["customer_id"],
        },
    },
    {
        "name": "tool_b_lookup",
        "description": "Look up order via Orders API (ISO 8601 + English statuses).",
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "tool_c_lookup",
        "description": "Look up shipment via Logistics API (DD/MM/YYYY + single-char codes).",
        "input_schema": {
            "type": "object",
            "properties": {"shipment_id": {"type": "string"}},
            "required": ["shipment_id"],
        },
    },
    {
        "name": "aml_check",
        "description": "Run AML compliance check — prerequisite for transfer_funds. Returns pass/fail.",
        "input_schema": {
            "type": "object",
            "properties": {"customer_id": {"type": "string"}},
            "required": ["customer_id"],
        },
    },
    {
        "name": "transfer_funds",
        "description": "International transfer — requires prior passing aml_check in current session (100% enforcement).",
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "Destination IBAN/account"},
                "amount": {"type": "number"},
            },
            "required": ["to", "amount"],
        },
    },
    {
        "name": "process_refund",
        "description": "Process refund — blocked by PreToolUse if amount > $500 (escalation to human).",
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "string"},
                "amount": {"type": "number"},
            },
            "required": ["customer_id", "amount"],
        },
    },
]

# Dispatch table for raw impls (PostToolUse wraps outputs; PreToolUse gates before call)
TOOL_IMPL: dict[str, Any] = {
    "tool_a_lookup": lambda inp: tool_a_handler(inp.get("customer_id", "C-001")),
    "tool_b_lookup": lambda inp: tool_b_handler(inp.get("order_id", "ORD-42")),
    "tool_c_lookup": lambda inp: tool_c_handler(inp.get("shipment_id", "SHP-7")),
    "aml_check": lambda inp: aml_check_impl(inp["customer_id"]),
    "transfer_funds": lambda inp: transfer_funds_impl(inp["to"], float(inp["amount"])),
    "process_refund": lambda inp: _process_refund_impl(inp["customer_id"], float(inp["amount"])),
}

# For live API: expose TOOL_IMPL names matching TOOLS.name
__all__ = ["TOOLS", "TOOL_IMPL", "tool_a_handler", "tool_b_handler", "tool_c_handler",
           "_process_refund_impl", "aml_check_impl", "transfer_funds_impl"]

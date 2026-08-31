"""
Structured Handoff Protocol — Self-contained summary for human agent (Exam Step 4)

Constraint: Human agent has NO access to conversation transcript.
The handoff summary is the ONLY information they receive.
Must include all 5 required fields — no placeholders, no empty strings.

Fields (exam tests all five):
  1. customer_id            — so human can pull up account
  2. conversation_summary    — what customer asked for + what was attempted
  3. root_cause_analysis     — agent's assessment of underlying issue
  4. refund_amount           — specific financial figure (or null if N/A)
  5. recommended_action      — what human should do next

Also covers multi-concern decomposition: each concern gets its own section
in conversation_summary / root_cause / recommended_action.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from typing import Any


@dataclass
class HandoffSummary:
    customer_id: str
    conversation_summary: str
    root_cause_analysis: str
    refund_amount: float | None  # null if no refund involved; otherwise exact figure
    recommended_action: str

    # Optional: per-concern breakdown for multi-concern requests (exam expects decomposition)
    concerns: list[dict[str, str]] | None = None  # [{"concern": "...", "status": "...", "detail": "..."}]

    def is_complete(self) -> tuple[bool, list[str]]:
        """Validate all 5 required fields are non-empty / non-placeholder."""
        errors: list[str] = []
        if not self.customer_id or self.customer_id.strip() in ("", "TBD", "N/A", "placeholder"):
            errors.append("customer_id missing or placeholder")
        if not self.conversation_summary or len(self.conversation_summary.strip()) < 20:
            errors.append("conversation_summary missing or too short (must describe request + attempts)")
        if not self.root_cause_analysis or len(self.root_cause_analysis.strip()) < 20:
            errors.append("root_cause_analysis missing or too short")
        if self.refund_amount is not None and self.refund_amount < 0:
            errors.append("refund_amount cannot be negative")
        # refund_amount may be null if N/A, but if financial issue exists it MUST be set
        if not self.recommended_action or len(self.recommended_action.strip()) < 20:
            errors.append("recommended_action missing or too short")
        # Detect placeholder text
        for field_name in ("conversation_summary", "root_cause_analysis", "recommended_action"):
            val = getattr(self, field_name, "")
            if isinstance(val, str) and any(p in val.lower() for p in ["todo", "placeholder", "tbd", "fill in"]):
                errors.append(f"{field_name} contains placeholder text")
        return (len(errors) == 0, errors)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compile_handoff(
    *,
    customer_id: str,
    conversation_summary: str,
    root_cause_analysis: str,
    refund_amount: float | None,
    recommended_action: str,
    concerns: list[dict[str, str]] | None = None,
) -> HandoffSummary:
    """Produce a complete, self-contained handoff. Caller must populate all 5 fields."""
    return HandoffSummary(
        customer_id=customer_id,
        conversation_summary=conversation_summary,
        root_cause_analysis=root_cause_analysis,
        refund_amount=refund_amount,
        recommended_action=recommended_action,
        concerns=concerns,
    )


# ---------------------------------------------------------------------------
# Example handoffs used in tests
# ---------------------------------------------------------------------------
def example_single_concern_handoff() -> HandoffSummary:
    """Refund-only handoff — baseline for single-concern test."""
    return compile_handoff(
        customer_id="CUST-1001",
        conversation_summary=(
            "Customer Alice (alice@example.com) requested a refund of $199.99 for order ORD-5001 "
            "(Wireless Headphones, delivered). Agent verified identity via get_customer and confirmed "
            "order via lookup_order. Refund gate passed but payment provider returned 'refund window expired' "
            "for this order. Agent retried once with same result."
        ),
        root_cause_analysis=(
            "Refund failed not due to verification but due to merchant policy: order delivered >90 days ago "
            "exceeds refund window. Customer eligible for store credit per policy, but not direct refund."
        ),
        refund_amount=199.99,
        recommended_action=(
            "Human agent: offer store credit of $199.99 to CUST-1001 for ORD-5001, or escalate to policy exception "
            "queue if customer insists on card refund. Reference refund attempt REF-CUST-1001-19999 (blocked by provider)."
        ),
    )


def example_multi_concern_handoff() -> HandoffSummary:
    """
    Multi-concern handoff — exam expects decomposition of:
      1) return/refund (ORD-5001, $199.99)
      2) billing dispute (ORD-5003 annual subscription duplicate charge, $299.00)
      3) account update (shipping address change)
    All three must appear in the summary — no concern omitted.
    """
    return compile_handoff(
        customer_id="CUST-1001",
        conversation_summary=(
            "Customer Alice (alice@example.com, CUST-1001) submitted a multi-concern request in one message:\n"
            "  (1) Return/refund for ORD-5001 (Wireless Headphones, $199.99, delivered) — wants refund to original card.\n"
            "  (2) Billing dispute for ORD-5003 (Annual Subscription, $299.00) — states duplicate charge on 2026-08-15.\n"
            "  (3) Account update — wants shipping address changed to 123 New St, Portland, OR 97201.\n"
            "Investigation (parallel): get_customer verified CUST-1001; lookup_order confirmed ORD-5001 and ORD-5003; "
            "address verification via get_customer profile. Refund gate passed for (1); (2) requires billing team review; "
            "(3) address change ready to apply pending confirmation."
        ),
        root_cause_analysis=(
            "Concerns have distinct root causes:\n"
            "  (1) Refund: standard return within policy — refundable.\n"
            "  (2) Billing dispute: possible duplicate charge for ORD-5003 — needs transaction-level verification that the support agent cannot perform.\n"
            "  (3) Account update: address change is straightforward and does not require escalation by itself.\n"
            "Escalation required because (2) exceeds agent authority and (1)+(2) together need human approval per dual-financial-action policy."
        ),
        refund_amount=199.99,  # primary refund; dispute amount ($299) noted in summary/recommended_action
        recommended_action=(
            "Human agent:\n"
            "  1) Process refund of $199.99 for ORD-5001 to CUST-1001 (verification already completed, gate passed).\n"
            "  2) Open billing investigation for ORD-5003 duplicate $299.00 charge on 2026-08-15; refund if confirmed duplicate.\n"
            "  3) Update shipping address to 123 New St, Portland, OR 97201 after customer confirms via verification.\n"
            "Total financial exposure: $498.99 if both refunds approved."
        ),
        concerns=[
            {"concern": "return/refund ORD-5001", "status": "verified, gate passed, ready to refund", "detail": "$199.99 Wireless Headphones, delivered"},
            {"concern": "billing dispute ORD-5003", "status": "needs human investigation", "detail": "$299.00 Annual Subscription duplicate charge 2026-08-15"},
            {"concern": "account update - shipping address", "status": "verified, ready to apply", "detail": "Change to 123 New St, Portland, OR 97201"},
        ],
    )

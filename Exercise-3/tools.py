"""
Tool definitions with JSON Schema input_schema — Exam Step 1

Three tools create the exact workflow dependency where programmatic enforcement is required:
  get_customer -> process_refund (gate blocks refund until verified customer exists)
  lookup_order is independent but shares session context (parallel investigation)
"""
from typing import Any

# ---------------------------------------------------------------------------
# Mock databases
# ---------------------------------------------------------------------------
CUSTOMERS = {
    "alice@example.com": {"customer_id": "CUST-1001", "name": "Alice", "email": "alice@example.com", "verified": True},
    "alice": {"customer_id": "CUST-1001", "name": "Alice", "email": "alice@example.com", "verified": True},
    "bob@example.com": {"customer_id": "CUST-1002", "name": "Bob", "email": "bob@example.com", "verified": True},
    "bob": {"customer_id": "CUST-1002", "name": "Bob", "email": "bob@example.com", "verified": True},
    "unverified@example.com": {"customer_id": "CUST-1003", "name": "Eve", "email": "unverified@example.com", "verified": False},
}

ORDERS = {
    "ORD-5001": {"order_id": "ORD-5001", "customer_id": "CUST-1001", "item": "Wireless Headphones", "amount": 199.99, "status": "delivered"},
    "ORD-5002": {"order_id": "ORD-5002", "customer_id": "CUST-1001", "item": "Laptop Stand", "amount": 49.99, "status": "delivered"},
    "ORD-5003": {"order_id": "ORD-5003", "customer_id": "CUST-1002", "item": "Annual Subscription", "amount": 299.00, "status": "active"},
}

# ---------------------------------------------------------------------------
# Tool implementations (pure functions; gate wraps process_refund)
# ---------------------------------------------------------------------------

def get_customer(identifier: str) -> dict[str, Any]:
    """Returns customer ID and verification status. Accepts name or email."""
    key = identifier.strip().lower()
    customer = CUSTOMERS.get(key)
    if customer is None:
        return {"error": f"No customer found for '{identifier}'", "verified": False, "customer_id": None}
    return customer


def lookup_order(order_id: str) -> dict[str, Any]:
    """Returns order details for a given order ID."""
    order = ORDERS.get(order_id.strip().upper())
    if order is None:
        return {"error": f"Order '{order_id}' not found"}
    return order


def _process_refund_impl(customer_id: str, amount: float) -> dict[str, Any]:
    """Inner impl — only called after gate passes. Processes refund."""
    # In production this would call payment provider; here we mock success
    return {
        "status": "refunded",
        "customer_id": customer_id,
        "amount": amount,
        "refund_id": f"REF-{customer_id}-{int(amount*100)}",
        "message": f"Refund of ${amount:.2f} processed for {customer_id}",
    }

# ---------------------------------------------------------------------------
# JSON Schema tool definitions (Messages API / Claude Agent SDK compatible)
# ---------------------------------------------------------------------------
TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_customer",
        "description": "Look up a customer by name or email. Returns customer_id and verification status. MUST be called before any financial operation.",
        "input_schema": {
            "type": "object",
            "properties": {
                "identifier": {
                    "type": "string",
                    "description": "Customer name or email address, e.g. 'alice@example.com' or 'Alice'",
                }
            },
            "required": ["identifier"],
        },
    },
    {
        "name": "lookup_order",
        "description": "Look up order details by order ID. Returns item, amount, status, and customer association.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "string",
                    "description": "Order ID, e.g. 'ORD-5001'",
                }
            },
            "required": ["order_id"],
        },
    },
    {
        "name": "process_refund",
        "description": "Process a refund for a verified customer. Requires prior identity verification via get_customer in the current session.",
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_id": {
                    "type": "string",
                    "description": "Verified customer ID, e.g. 'CUST-1001' (must match get_customer result)",
                },
                "amount": {
                    "type": "number",
                    "description": "Refund amount in dollars, e.g. 199.99",
                },
            },
            "required": ["customer_id", "amount"],
        },
    },
]

# Unified dispatcher map (gate intercepts process_refund)
TOOL_IMPL = {
    "get_customer": get_customer,
    "lookup_order": lookup_order,
    "process_refund": _process_refund_impl,  # gated — do not call directly, use gated_process_refund
}

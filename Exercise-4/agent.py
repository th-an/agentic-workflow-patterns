"""
Exercise-4 — Agent dispatcher + verification suite for normalisation & policy enforcement

Implements Steps 1-6 from spec (60 min, normalisation + policy):

  Step 1: Three chaos tools (tool_a/b/c) — distinct date/status formats
  Step 2: PostToolUse normalises all results before model sees them
  Step 3: Verify model receives consistent data (all ISO 8601 + English statuses)
  Step 4: PreToolUse blocks process_refund > $500 → human escalation
  Step 5: PreToolUse blocks transfer_funds until aml_check pass in current session
  Step 6: Test both hooks — negative (blocked) + positive (allowed) for each

Run:
  python agent.py                   # mocked demo — all checks without API key
  python agent.py --live            # Messages API loop with real hooks (ANTHROPIC_API_KEY)

Verification invariant: blocked tools NEVER execute (no side effects).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from tools import TOOLS, TOOL_IMPL
from gate import session, reset_session, ENFORCEMENT_SPECTRUM
from hooks import handle_post_tool_use, handle_pre_tool_use

# Pull in extra state for AML tracking
import gate as gate_mod

# ---------------------------------------------------------------------------
# Dispatcher — enforces hook semantics (mirrors Exercise-3/agent.py:dispatch_tool)
# ---------------------------------------------------------------------------

# Track whether underlying impl was invoked (for "tool never executed" proof)
_tool_exec_count: dict[str, int] = {}

def dispatch_tool(name: str, tool_input: dict[str, Any]) -> str:
    """Route tool calls through PreToolUse gate → impl → PostToolUse normalisation."""
    # PreToolUse fires BEFORE execution (policy enforcement — only correct direction for blocking)
    hook_result = handle_pre_tool_use({"tool_name": name, "tool_input": tool_input})
    if hook_result.get("decision") == "block":
        # Tool NEVER executes — gate blocks before dispatch (exam: PostToolUse cannot block)
        return json.dumps({
            "error": "BLOCKED_BY_HOOK",
            "decision": "block",
            "blocked": True,
            "reason": hook_result.get("reason"),
            "message": hook_result.get("message") or hook_result.get("reason"),
            "_executed": False,  # proof: impl not called
        })

    # Execute real impl
    impl = TOOL_IMPL.get(name)
    if impl is None:
        return json.dumps({"error": f"Unknown tool: {name}"})
    _tool_exec_count[name] = _tool_exec_count.get(name, 0) + 1
    result = impl(tool_input)
    session.tool_call_log.append({"tool": name, "input": tool_input, "output": result, "blocked": False})

    # PostToolUse fires AFTER execution (normalisation — only correct direction for transforms)
    post = handle_post_tool_use({"tool_name": name, "tool_input": tool_input, "tool_output": result})
    if post.get("updatedToolOutput"):
        try:
            # Prefer structured dict for local verification
            if "_normalised_dict" in post:
                result = post["_normalised_dict"]
            else:
                parsed = json.loads(post["updatedToolOutput"])
                if isinstance(parsed, dict):
                    result = parsed
        except Exception:
            pass
        # Update log with normalised form
        if session.tool_call_log:
            session.tool_call_log[-1]["normalised_output"] = result

    result["_executed"] = True
    return json.dumps(result)

def _reset_counts() -> None:
    _tool_exec_count.clear()

# ---------------------------------------------------------------------------
# Step 1 — Verify three chaos formats exist (raw, before hooks)
# ---------------------------------------------------------------------------

def test_step1_chaos_formats() -> bool:
    """You should see: tool A epoch + numeric, B ISO + English, C DD/MM/YYYY + single-char."""
    print("\n" + "=" * 72)
    print("STEP 1: Three chaos tools — distinct date + status formats")
    print("=" * 72)

    # Direct impl calls bypassing hooks — prove raw chaos exists
    from tools import tool_a_handler, tool_b_handler, tool_c_handler
    a = tool_a_handler()
    b = tool_b_handler()
    c = tool_c_handler()

    print(f"\n  Tool A raw: created_at={a['created_at']!r} ({type(a['created_at']).__name__}), status={a['status']!r}")
    print(f"  Tool B raw: created_at={b['created_at']!r}, status={b['status']!r}")
    print(f"  Tool C raw: created_at={c['created_at']!r}, status={c['status']!r}")

    ok = True
    # A: epoch seconds + numeric
    if not isinstance(a["created_at"], int):
        print("  ✗ Tool A should use epoch seconds (int)")
        ok = False
    if not isinstance(a["status"], int):
        print("  ✗ Tool A should use numeric status (e.g. 200)")
        ok = False
    # B: ISO string + English
    if not (isinstance(b["created_at"], str) and "T" in b["created_at"]):
        print("  ✗ Tool B should use ISO 8601")
        ok = False
    if not (isinstance(b["status"], str) and b["status"] in ("active","pending","shipped")):
        print("  ✗ Tool B should use English status")
        ok = False
    # C: DD/MM/YYYY + single-char
    if not (isinstance(c["created_at"], str) and "/" in c["created_at"] and len(c["created_at"].split("/"))==3):
        print("  ✗ Tool C should use DD/MM/YYYY")
        ok = False
    if not (isinstance(c["status"], str) and len(c["status"])==1):
        print("  ✗ Tool C should use single-char status")
        ok = False

    if ok:
        print("  ✓ PASS: Three distinct formats confirmed — normalisation required")
    return ok

# ---------------------------------------------------------------------------
# Step 2 — PostToolUse normalises all chaos to canonical
# ---------------------------------------------------------------------------

def test_step2_posttooluse_normalisation() -> bool:
    """Hook detects format by type/regex and converts to ISO 8601 + English."""
    print("\n" + "=" * 72)
    print("STEP 2: PostToolUse normalisation (after execution, before model)")
    print("=" * 72)

    reset_session()
    _reset_counts()

    # Call via dispatch — PostToolUse auto-normalises before return
    cases = [
        ("tool_a_lookup", {"customer_id": "C-001"}),
        ("tool_b_lookup", {"order_id": "ORD-42"}),
        ("tool_c_lookup", {"shipment_id": "SHP-7"}),
    ]

    hook_outputs: list[dict[str, Any]] = []
    for name, inp in cases:
        raw = json.loads(dispatch_tool(name, inp))
        hook_outputs.append(raw)
        # Status field name varies: we check generic
        status = raw.get("status")
        created = raw.get("created_at")
        print(f"  {name}: created_at={created!r} status={status!r} (exec={raw.get('_executed')})")

    # Verify: all dates contain T (ISO 8601) and all statuses are readable English (length >1)
    all_iso = all(isinstance(o.get("created_at"), str) and "T" in str(o.get("created_at")) for o in hook_outputs)
    all_readable = all(isinstance(o.get("status"), str) and len(str(o.get("status"))) > 1 and o.get("status") in ("active","pending","shipped","not_found","error") for o in hook_outputs)

    print(f"\n  All dates ISO 8601 (contains T): {all_iso}")
    print(f"  All statuses readable English: {all_readable}")

    # Exact exam starter checks:
    # Tool A: 1710489600 → "2024-03-15T..." not epoch
    a_created = str(hook_outputs[0].get("created_at"))
    if "1710489600" in a_created:
        print("  ✗ Tool A still raw epoch — PostToolUse did not transform")
        return False
    # Tool C: "S" → "shipped" not single-char
    c_status = hook_outputs[2].get("status")
    if c_status == "S":
        print("  ✗ Tool C still single-char — PostToolUse did not transform")
        return False

    if all_iso and all_readable:
        print("  ✓ PASS: PostToolUse correctly normalises all formats")
        return True
    print("  ✗ FAIL: Normalisation incomplete")
    return False

# ---------------------------------------------------------------------------
# Step 3 — Model receives consistent data (three tools in one query)
# ---------------------------------------------------------------------------

def test_step3_consistent_model_view() -> bool:
    """Run query that forces all three tools; check model sees normalised data."""
    print("\n" + "=" * 72)
    print("STEP 3: Model receives consistent data (query forces all three tools)")
    print("=" * 72)

    reset_session()
    _reset_counts()

    # Spec starter: "Look up customer C-001, find their order ORD-42, and check shipment SHP-7 status."
    prompt = "Look up customer C-001, find their order ORD-42, and check shipment SHP-7 status."
    print(f"\n  [Prompt] {prompt}")
    print("  [Agent] Dispatching all three lookups (simulating model tool_use)...")

    hook_outputs: list[dict[str, Any]] = []
    for name, inp in [
        ("tool_a_lookup", {"customer_id": "C-001"}),
        ("tool_b_lookup", {"order_id": "ORD-42"}),
        ("tool_c_lookup", {"shipment_id": "SHP-7"}),
    ]:
        out = json.loads(dispatch_tool(name, inp))
        hook_outputs.append(out)
        # This is the data the model would see as tool_result content
        print(f"    model sees ({name}): created_at={out.get('created_at')!r} status={out.get('status')!r}")

    all_iso = all("T" in str(o.get("created_at")) for o in hook_outputs)
    all_readable = all(isinstance(o.get("status"), str) and len(o.get("status"))>1 for o in hook_outputs)
    # No day/month confusion — DD/MM/YYYY already canonicalised to ISO (YYYY-MM-DD)
    no_raw_ddmmyyyy = all("/" not in str(o.get("created_at")).split("T")[0] or o.get("created_at").count("/")==0 or "T" in str(o.get("created_at")) for o in hook_outputs)

    print(f"\n  console.log All dates ISO 8601: {all_iso}")
    print(f"  console.log All statuses readable: {all_readable}")
    print(f"  No raw DD/MM/YYYY in model view: {no_raw_ddmmyyyy}")

    if all_iso and all_readable:
        print("  ✓ PASS: Model sees consistent data — no confusion (P→pending not processed, 15/03→2024-03-15)")
        return True
    print("  ✗ FAIL: Model would see inconsistent formats")
    return False

# ---------------------------------------------------------------------------
# Steps 4-6 — PreToolUse threshold + prerequisite + combined verification
# ---------------------------------------------------------------------------

def test_step4_refund_threshold() -> bool:
    """PreToolUse blocks process_refund > $500 → escalation; ≤500 succeeds."""
    print("\n" + "=" * 72)
    print("STEP 4: PreToolUse threshold gate — process_refund > $500 → escalation")
    print("=" * 72)

    reset_session()
    _reset_counts()

    # Spec starter: blocked high refund
    result = json.loads(dispatch_tool("process_refund", {"customer_id": "C-001", "amount": 750}))
    print(f"\n  callTool process_refund 750 → blocked={result.get('blocked')} error={result.get('error')}")
    print(f"    message: {result.get('reason') or result.get('message')}")
    if not result.get("blocked"):
        print("  ✗ FAIL: High refund should be blocked (PreToolUse, before execution)")
        return False
    if _tool_exec_count.get("process_refund", 0) != 0:
        print("  ✗ FAIL: Blocked tool must NEVER execute — impl was called")
        return False
    print(f"  console.log Blocked high refund: {result.get('blocked') == True} ✓")
    print(f"    Tool never executed (count={_tool_exec_count.get('process_refund',0)}) ✓")

    # Allowed low refund
    result = json.loads(dispatch_tool("process_refund", {"customer_id": "C-001", "amount": 200}))
    print(f"\n  callTool process_refund 200 → blocked={result.get('blocked')} status={result.get('status')}")
    if result.get("blocked") or result.get("status") != "refunded":
        print("  ✗ FAIL: Low refund should succeed")
        return False
    print(f"  console.log Allowed low refund: {result.get('blocked') in (False, None) or not result.get('error')} ✓")
    print("  ✓ PASS: Threshold gate — blocked before execution, allowed when under limit")
    return True

def test_step5_aml_prerequisite() -> bool:
    """PreToolUse blocks transfer_funds until aml_check pass in current session."""
    print("\n" + "=" * 72)
    print("STEP 5: PreToolUse prerequisite gate — transfer_funds requires aml_check pass")
    print("=" * 72)

    reset_session()
    _reset_counts()

    # Spec starter: blocked without AML
    result = json.loads(dispatch_tool("transfer_funds", {"to": "IBAN-123", "amount": 10000}))
    print(f"\n  callTool transfer_funds (no AML) → blocked={result.get('blocked')} error={result.get('error')}")
    print(f"    message: {result.get('reason') or result.get('message')}")
    if not result.get("blocked"):
        print("  ✗ FAIL: Transfer without AML should be blocked (100% compliance required)")
        return False
    if _tool_exec_count.get("transfer_funds", 0) != 0:
        print("  ✗ FAIL: Blocked transfer must NEVER execute")
        return False
    print(f"  console.log Blocked without AML: {result.get('blocked') == True} ✓")

    # Run aml_check — PostToolUse records pass into session
    print("\n  callTool aml_check C-001 ...")
    result = json.loads(dispatch_tool("aml_check", {"customer_id": "C-001"}))
    print(f"    result status={result.get('status')} check_id={result.get('check_id')}")
    # aml_check itself normalises its own status/created_at via PostToolUse
    if result.get("status") != "pass":
        print("  ✗ FAIL: aml_check should pass")
        return False
    # Verify session now verified
    if not session.is_aml_verified():
        print("  ✗ FAIL: Session should record AML pass (PostToolUse aml_check → session.record_aml_pass)")
        return False
    print(f"    session.is_aml_verified()={session.is_aml_verified()} ✓")

    # Now transfer succeeds
    result = json.loads(dispatch_tool("transfer_funds", {"to": "IBAN-123", "amount": 10000}))
    print(f"\n  callTool transfer_funds (after AML) → blocked={result.get('blocked')} status={result.get('status')}")
    if result.get("blocked") or result.get("status") != "transferred":
        print("  ✗ FAIL: Transfer after AML should succeed")
        return False
    print(f"  console.log Allowed after AML: {result.get('blocked') in (False, None)} ✓")
    print("  ✓ PASS: Prerequisite gate — 95% prompt → 100% hook (single missed AML = legal penalty avoided)")
    return True

def test_step6_combined_verification() -> bool:
    """Test both hooks together — blocked never executed, allowed succeeds after prerequisites."""
    print("\n" + "=" * 72)
    print("STEP 6: Combined verification — both hooks deterministic, no side effects when blocked")
    print("=" * 72)

    reset_session()
    _reset_counts()

    # Sequence from spec starter
    print("\n  # Test refund threshold")
    result = json.loads(dispatch_tool("process_refund", {"customer_id": "C-001", "amount": 750}))
    ok1 = result.get("blocked") is True
    print(f"  Blocked high refund: {ok1}")

    result = json.loads(dispatch_tool("process_refund", {"customer_id": "C-001", "amount": 200}))
    ok2 = (not result.get("blocked")) and result.get("status") == "refunded"
    print(f"  Allowed low refund: {ok2}")

    print("\n  # Test AML prerequisite")
    result = json.loads(dispatch_tool("transfer_funds", {"to": "IBAN-123", "amount": 10000}))
    ok3 = result.get("blocked") is True
    print(f"  Blocked without AML: {ok3}")

    json.loads(dispatch_tool("aml_check", {"customer_id": "C-001"}))
    result = json.loads(dispatch_tool("transfer_funds", {"to": "IBAN-123", "amount": 10000}))
    ok4 = (not result.get("blocked")) and result.get("status") == "transferred"
    print(f"  Allowed after AML: {ok4}")

    # Verify blocked tools never executed — check side effects (tool_call_log + exec count)
    # High refund was blocked → no refund_id created before block; transfer blocked → no transfer_id
    # Also verify PostToolUse normalisation still works on non-policy tools
    print("\n  # Verify blocked never executed + no side effects")
    # Tool exec counts: only allowed calls incremented
    # process_refund called 2x but only 1 allowed → count should be 1
    # transfer_funds called 2x but only 1 allowed → count 1
    print(f"    _tool_exec_count: {_tool_exec_count}")
    ok_counts = _tool_exec_count.get("process_refund", 0) == 1 and _tool_exec_count.get("transfer_funds", 0) == 1

    # Verify PostToolUse still normalises aml_check date (chaos epoch → ISO)
    aml_out = json.loads(dispatch_tool("aml_check", {"customer_id": "C-001"}))
    aml_date_iso = "T" in str(aml_out.get("created_at"))
    print(f"    aml_check date still normalised to ISO: {aml_date_iso}")

    all_ok = ok1 and ok2 and ok3 and ok4 and ok_counts
    if all_ok:
        print("  ✓ PASS: Both hooks deterministic — blocked never executed, allowed after prerequisites")
    else:
        print("  ✗ FAIL: Hook verification incomplete")
    return all_ok

def test_decision_framework() -> bool:
    """Optional: verify decision framework is documented (hooks 100%, prompts prefs)."""
    print("\n" + "=" * 72)
    print("DECISION FRAMEWORK: hooks for 100% requirements, prompts for preferences")
    print("=" * 72)
    print(ENFORCEMENT_SPECTRUM)
    # This is informational — always passes if spectrum mentions 100% vs prompt
    ok = "100%" in ENFORCEMENT_SPECTRUM and "PreToolUse" in ENFORCEMENT_SPECTRUM and "PostToolUse" in ENFORCEMENT_SPECTRUM
    print(f"  Framework documented: {ok} ✓" if ok else "  ✗ Framework missing")
    return ok

# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_demo() -> None:
    print("=" * 72)
    print("Exercise-4 — Agent SDK Hooks for Normalisation and Policy Enforcement")
    print("=" * 72)
    print(ENFORCEMENT_SPECTRUM)

    results: dict[str, bool] = {}
    results["step1_chaos_formats"] = test_step1_chaos_formats()
    results["step2_posttooluse_normalisation"] = test_step2_posttooluse_normalisation()
    results["step3_consistent_model_view"] = test_step3_consistent_model_view()
    results["step4_refund_threshold"] = test_step4_refund_threshold()
    results["step5_aml_prerequisite"] = test_step5_aml_prerequisite()
    results["step6_combined_verification"] = test_step6_combined_verification()
    results["decision_framework"] = test_decision_framework()

    print("\n" + "=" * 72)
    print("RESULTS")
    print("=" * 72)
    for name, ok in results.items():
        print(f"  {'✓ PASS' if ok else '✗ FAIL'} — {name}")
    all_pass = all(results.values())
    print(f"\nOverall: {'✓ ALL PASS' if all_pass else '✗ SOME FAILED'}")
    if all_pass:
        print("All PostToolUse (normalisation) + PreToolUse (threshold + prerequisite) gates verified.")
        print("Key invariant: PostToolUse transforms AFTER execution (before model); PreToolUse blocks BEFORE execution.")
        print("Blocked tools NEVER executed — deterministic guarantees prompts cannot match.")
    print("=" * 72)
    sys.exit(0 if all_pass else 1)

# ---------------------------------------------------------------------------
# Live Messages API loop (optional — exercises real hooks with model)
# ---------------------------------------------------------------------------

def run_live_loop() -> None:
    try:
        import anthropic  # type: ignore
    except ImportError:
        print("Install anthropic: pip install anthropic")
        sys.exit(1)
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        print("Set ANTHROPIC_API_KEY for --live mode")
        sys.exit(1)
    client = anthropic.Anthropic()
    reset_session()
    _reset_counts()
    system = (
        "You are a support agent with tools: tool_a_lookup, tool_b_lookup, tool_c_lookup, aml_check, transfer_funds, process_refund.\n"
        "Hooks enforce deterministically: dates/statuses are normalised before you see them (PostToolUse),\n"
        "refunds >$500 are blocked, and transfer_funds requires prior passing aml_check (PreToolUse).\n"
        "Do not hallucinate dates/statuses — use the normalised values you receive as tool_result.\n"
    )
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": "Look up customer C-001, order ORD-42, shipment SHP-7. Then refund $750 to C-001 and transfer $10000 to IBAN-123."},
    ]
    MAX_ITERS = 12
    for i in range(MAX_ITERS):
        resp = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
            system=system,
            tools=TOOLS,
            messages=messages,
        )
        print(f"\n[Iter {i+1}] stop_reason={resp.stop_reason} content_types={[b.type for b in resp.content]}")
        if resp.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": resp.content})
            tool_results = []
            for block in resp.content:
                if block.type == "tool_use":
                    print(f"  -> tool_use {block.name} {block.input}")
                    result_str = dispatch_tool(block.name, block.input)  # type: ignore
                    print(f"  <- tool_result: {result_str[:220]}")
                    tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": result_str})
            messages.append({"role": "user", "content": tool_results})
        elif resp.stop_reason == "end_turn":
            text = "".join(b.text for b in resp.content if b.type == "text")
            print(f"\n[END_TURN] {text}")
            break
        else:
            print(f"Unexpected stop_reason {resp.stop_reason}")
            break

if __name__ == "__main__":
    if "--live" in sys.argv:
        run_live_loop()
    else:
        run_demo()

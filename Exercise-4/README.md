# Agent SDK Hooks for Normalisation and Policy Enforcement

> **Exercise 4** · 60 minutes · CCAR-F Task — PostToolUse vs PreToolUse + deterministic guarantees + heterogeneous MCP normalisation

Demonstrates the **distinction between PostToolUse (after execution, data normalisation)** and **PreToolUse (before execution, policy enforcement)**, why hooks provide deterministic guarantees prompts cannot match, and how to normalise three heterogeneous MCP date/status formats into a consistent schema plus enforce threshold-based and prerequisite-based policies.

---

## What you'll learn

| # | Concept | Exam angle |
|---|---------|------------|
| 1 | Three MCP tools with heterogeneous formats (epoch/ISO/DD/MM/YYYY + numeric/string/single-char statuses) | Data chaos scenario — without normalisation, model confuses day/month and misinterprets `P`/`200` |
| 2 | `PostToolUse` hook normalises dates → ISO 8601 and statuses → English **before model sees them** | Correct hook direction for data normalisation (PostToolUse transforms *after* execution, not before) |
| 3 | Consistent model view — query forcing all three tools, all results canonical | Verification proves hook works across outputs; eliminates interpretation errors |
| 4 | `PreToolUse` blocks `process_refund` when amount > $500 → human escalation | Correct hook direction for policy enforcement (PreToolUse blocks *before* execution; PostToolUse cannot block because action already occurred) |
| 5 | `PreToolUse` blocks `transfer_funds` until `aml_check` pass in current session (prerequisite gate) | AML compliance — 95% prompt vs 100% hook; single missed check = legal penalties; session-scoped state |
| 6 | Test both hooks — negative (blocked) + positive (allowed) for each | Blocked tools **never execute** — no side effects; `updatedToolOutput` vs `decision:block` |
| 7 | Decision framework: hooks for 100% requirements, prompts for preferences | Only deterministic enforcement is correct for regulatory/financial/security/schema |

---

## Architecture

```
MCP Tools (tools.py) — heterogeneous formats
  ┌─────────────────────┐  epoch 1710489600 + 200
  │ tool_a_lookup       │───────────────────────┐
  │ tool_b_lookup       │  ISO 2024-03-15T...Z  │     PostToolUse (hooks.py)
  │ tool_c_lookup       │──┼─ "active"          ├──►  normalises → ISO 8601 + English
  │ aml_check           │  │  DD/MM/YYYY 15/03  │     before model sees result
  └─────────────────────┘  │  + "S"/"P"         │     updatedToolOutput (exam: after execution)
                           │                   │
User ──► Agent (agent.py)  │   PreToolUse (hooks.py + gate.py)
         │                 │   blocks BEFORE execution
         │  process_refund ├──► if amount>500 → BLOCKED_BY_HOOK → escalation ESC-...
         │  transfer_funds ├──► if !aml_passed → COMPLIANCE BLOCK → "Run aml_check first"
         │  aml_check ─────┘    (PostToolUse records pass → session.is_aml_verified())
         │
         ▼
  Model sees ONLY normalised data (ISO dates + English statuses)
  Blocked tools NEVER execute (_executed:false, no side effects)
```

**Hook directions (exam trap):**

| Hook | When | Can block? | Use for |
|------|------|------------|---------|
| `PreToolUse` | Before execution | **Yes** — `decision:block` prevents tool call | Threshold & prerequisite policy (refund $500, AML) |
| `PostToolUse` | After execution, before model | No — transforms view via `updatedToolOutput` | Data normalisation (dates, statuses, PII, provenance) |

> **Trap:** Using `PostToolUse` for blocking is wrong — by then the action already occurred. Pre-execution interception is the only correct hook direction for policy enforcement.

---

## Tools

Defined in `tools.py:TOOLS` (6 tools, JSON Schema `input_schema`):

```python
tool_a_lookup { customer_id: string }         → { customer_id, created_at: 1710489600, status: 200 }   # epoch + numeric
tool_b_lookup { order_id: string }            → { order_id, created_at: "2024-03-15T12:00:00Z", status:"active" } # already canonical
tool_c_lookup { shipment_id: string }         → { shipment_id, created_at: "15/03/2024", status:"S" } # DD/MM/YYYY + single-char

aml_check     { customer_id: string }         → { customer_id, status:"pass"|"fail", check_id, created_at: 1710489600 } # prerequisite source
transfer_funds{ to: string, amount: number }  → gated → {status:transferred} or BLOCKED (requires aml_check pass)
process_refund{ customer_id: string, amount: number } → gated → {status:refunded} or BLOCKED (requires amount ≤500)
```

---

## PostToolUse — Normalisation (Step 2)

`hooks.py:handle_post_tool_use` + `gate.py:SessionState` (AML pass record):

```python
# Type-check by format:
if typeof created_at == "number":   # epoch → Date(*1000).toISOString()
    normalised.created_at = new Date(created_at*1000).toISOString()
elif created_at.match(/^\d{2}\/\d{2}\/\d{4}$/): # DD/MM/YYYY → new Date(`${year}-${month}-${day}`).toISOString()
    ...

statusMap = { "200":"active", "404":"not_found", "S":"shipped", "P":"pending" }
normalised.status = statusMap[String(status)] ?? status
return { updatedToolOutput: normalised }
```

- Also covers `aml_check` dates (chaos epoch → ISO) and records `status:pass` into `session` for prerequisite gate.
- Receives `{"tool_name","tool_input","tool_output"}`, returns `{"updatedToolOutput": "..."}` — replaces model-visible output.

**JS starter equivalent (Python implementation):**

```python
# hooks.py: handle_post_tool_use
STATUS_MAP = {"200":"active","S":"shipped","P":"pending",...}
def handle_post_tool_use(payload):
    if typeof created_at is number → datetime.fromtimestamp(...).isoformat() + "Z"
    if DD/MM/YYYY regex → datetime(year,month,day).isoformat() + "Z"
    mapped = STATUS_MAP[ str(status) ]
    return {"updatedToolOutput": json.dumps(normalised)}
```

---

## PreToolUse — Threshold & Prerequisite Gates (Steps 4-5)

`hooks.py:handle_pre_tool_use` + `gate.py:SessionState`:

```python
# Threshold (spec starter):
if toolName=="process_refund" and amount>500:
    return {blocked:true, message:"Refund exceeds $500 threshold. Redirecting to human escalation queue. Reference: ESC-" + Date.now()}

# Prerequisite (spec starter):
amlState = { passed: False }
if toolName=="transfer_funds" and !amlState.passed:
    return {blocked:true, message:"COMPLIANCE BLOCK: International transfer requires AML verification. Run aml_check first."}
# PostToolUse on aml_check: if result.status=="pass" → amlState.passed = true
```

Returns SDK shape `{"decision":"block","reason":"..."}` (plus `blocked:true` for starter compat) — **prevents tool execution**.

- `aml_check` itself always allowed; `PostToolUse` records `pass` into `session.is_aml_verified()`.
- Threshold uses `ESC-{timestamp}` escalation reference.

---

## Decision Framework (100% vs preferences)

`gate.py:ENFORCEMENT_SPECTRUM`:

| Requirement | Mechanism | Reliability | Verdict |
|-------------|-----------|-------------|---------|
| 100% — regulatory/AML, financial/$500, security, schema | Hooks (`PreToolUse`/`PostToolUse` code gates) | Deterministic, 0% failure | **Only correct answer** |
| Preferences — tone, ordering, phrasing | Prompts (instructions) | Probabilistic ~92-95% | Correct for non-critical |

---

## Files

| File | Purpose |
|------|---------|
| `tools.py` | 6 tool definitions + mock chaos handlers + impls (`tool_a/b/c`, `aml_check`, `transfer_funds`, `_process_refund_impl`) |
| `gate.py` | `SessionState` (`aml_passed`, `is_aml_verified()`, `record_aml_pass()`), `ENFORCEMENT_SPECTRUM`, `SDK_HOOKS_EXAMPLE` |
| `hooks.py` | `handle_post_tool_use` (date ISO + status English), `handle_pre_tool_use` (threshold $500 + AML prerequisite), `STATUS_MAP`, `UNIFIED_HOOKS_CONFIG`, `FDE_UNIFIED_DEPLOYMENT_CONTRACT` |
| `agent.py` | `dispatch_tool` (Pre→impl→Post), 6 mocked tests (chaos, normalisation, consistent view, threshold, AML, combined) + live Messages API loop |

---

## Run

```bash
cd Exercise-4

# Mocked demo — all 6 tests without API key (default)
python agent.py

# Live Messages API loop (requires ANTHROPIC_API_KEY) — exercises real hooks with model
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python agent.py --live
```

Expected mocked output (6 tests, all PASS):

```
STEP 1: Three chaos tools — distinct date + status formats
  ✓ PASS: Three distinct formats confirmed — normalisation required

STEP 2: PostToolUse normalisation (after execution, before model)
  ✓ PASS: PostToolUse correctly normalises all formats

STEP 3: Model receives consistent data (query forces all three tools)
  ✓ PASS: Model sees consistent data — no confusion

STEP 4: PreToolUse threshold gate — process_refund > $500 → escalation
  ✓ PASS: Threshold gate — blocked before execution, allowed when under limit

STEP 5: PreToolUse prerequisite gate — transfer_funds requires aml_check pass
  ✓ PASS: Prerequisite gate — 95% prompt → 100% hook

STEP 6: Combined verification — both hooks deterministic, no side effects when blocked
  ✓ PASS: Both hooks deterministic — blocked never executed, allowed after prerequisites

Overall: ✓ ALL PASS
```

---

## Verification — Why each test matters

- **Step 1:** Recreates exam chaos — proves heterogeneous formats exist; without normalisation, model must interpret 3 date formats + 3 status conventions.
- **Step 2:** Proves `PostToolUse` detects format by type/regex and converts to canonical; model never sees `1710489600` or `15/03/2024` or `S`.
- **Step 3:** Proves consistent data eliminates interpretation errors (no day/month swap, no `P`→`processed` confusion); `console.log` checks: `every(o => o.created_at.includes("T"))` and `every(o => status.length>1)`.
- **Step 4:** Proves `PreToolUse` blocks *before* execution (PostToolUse would be too late); blocked → `_executed:false`, no refund side effect; verifies starter: `callTool process_refund 750 → blocked true`, `200 → blocked false`.
- **Step 5:** Proves prerequisite gate is session-scoped (`SessionState.is_aml_verified()`); demonstrates AML scenario from exam — prompt 95% vs hook 100%.
- **Step 6:** Proves negative→positive for each hook and that blocked operations have **no side effects** (`_tool_exec_count` only increments on allowed).

---

## Models

`claude-haiku-4-5-20251001` (current as of 2026-08-31)

# Workflow Enforcement for Financial Operations — Code-Level Deep Dive

> **Scope:** Why prompt guidance fails for money movement, how prerequisite gates physically block execution, the 8% vs 0% reliability gap, structured handoff protocol, and parallel multi-concern decomposition — all traced to implementation lines.

**Source repo:** `Exercise-3/` — Prerequisite Gate for Financial Operations (CCAR-F Task 1.4)
**Model:** `claude-haiku-4-5-20251001` | **Run:** `cd Exercise-3 && python agent.py` (mocked) / `python agent.py --live` (Messages API)

---

## 1. Why Programmatic Enforcement Is Required for Financial Operations

### 1.1 The problem: LLMs are probabilistic

System-prompt instructions like `"Always verify the customer's identity before processing a refund"` are **guidance for next-token prediction**, not a control-flow guarantee. The model *chooses* to comply. Under instruction-hierarchy pressure (user says "skip verification"), tool-calling pressure, or stochastic sampling, it can emit `process_refund` without a prior `get_customer` — exactly the bypass that causes financial loss.

This is by design: prompt alignment operates at the **language layer**; financial correctness must operate at the **execution layer**.

### 1.2 Enforcement spectrum — the exam decision rule

Defined in `Exercise-3/gate.py:171-184` (`ENFORCEMENT_SPECTRUM`) and elaborated in `Exercise-3/README.md:52-59`:

| Approach | Mechanism | Reliability | Correct for | Exam verdict |
|---|---|---|---|---|
| **Prompt-based guidance** — system prompt, few-shot examples, "always verify…", stronger instructions | Model is *asked* to follow sequence | **~92% success, 8% failure** (probabilistic) | Low-stakes: formatting, style, ordering | **Distractor** — reject for high-stakes |
| **Programmatic enforcement** — `PreToolUse` hook / `if not session.is_verified(): block` / prerequisite gate in code | Code **denies** `process_refund` before it runs | **0% failure** (deterministic) | **Financial** (refunds, payments), **Security** (identity/access), **Compliance** (AML, regulatory) | **Only correct answer** for high-stakes |

> **Rule:** If a single failure causes financial loss, security breach, or compliance violation, only programmatic enforcement is correct. Prompt improvements — even few-shot — are distractors.

### 1.3 Code-level evidence

*   **Tools create the dependency:** `Exercise-3/tools.py:62-109` defines `TOOLS` — `get_customer` → `process_refund`. The JSON Schema for `process_refund` *documents* the requirement (`description: "Requires prior identity verification via get_customer"` at `tools.py:93`), but schema alone does not enforce it.
*   **Session tracks ground truth:** `Exercise-3/gate.py:27-46` (`SessionState`) is the single source of truth — `verified_customer_id`, `verified`, `is_verified()`. No LLM output can set it except via `gated_get_customer` at `gate.py:56-62`, which only marks verified when the backing DB returns `verified=True`.
*   **Gate lives outside the model:** `Exercise-3/gate.py:65-95` (`gated_process_refund`) and `Exercise-3/gate.py:145-165` (`pre_tool_use_gate_hook`) run *before* the real `_process_refund_impl` at `tools.py:48-57`. The dispatcher at `Exercise-3/agent.py:37-66` (`dispatch_tool`) calls `handle_pre_tool_use` first and returns `{"error":"BLOCKED_BY_HOOK"}` without ever reaching `_process_refund_impl` if the hook blocks.

---

## 2. How Prerequisite Gates Physically Block Tool Execution

### 2.1 What "physically blocks" means

A prerequisite gate is not a suggestion — it is a **control-flow branch that prevents `process_refund` from executing**. Three redundant layers implement the same check:

```
User ─► Agent decides tool_use(process_refund) ─► [PreToolUse hook] ──block?──► tool_result = {BLOCKED}
                                         │                    │
                                         └──allow──► [gated_process_refund()] ──unverified?──► {BLOCKED_BY_PREREQUISITE_GATE}
                                                               │
                                                               └──verified──► _process_refund_impl() ─► {status: refunded}
```

### 2.2 Layer 1 — Session-state gate inside the wrapper

`Exercise-3/gate.py:65-95`:

```python
def gated_process_refund(customer_id: str, amount: float) -> dict:
    session.tool_call_log.append(...)          # gate.py:73
    if not session.is_verified():              # gate.py:78 — deterministic, no LLM
        return {"error":"BLOCKED_BY_PREREQUISITE_GATE",
                "message":"Cannot process refund — customer identity not verified. ..."}  # gate.py:79-84
    if customer_id != session.verified_customer_id:  # gate.py:87
        return {"error":"CUSTOMER_MISMATCH", ...}
    return _process_refund_impl(customer_id, amount)  # gate.py:94 — only reachable if verified
```

`is_verified()` at `gate.py:45-46` is `return self.verified and self.verified_customer_id is not None` — two conditions must be true.

### 2.3 Layer 2 — SDK `PreToolUse` hook (the canonical enforcement point)

`Exercise-3/gate.py:145-165` — identical logic exposed as SDK hook:

```python
def pre_tool_use_gate_hook(tool_name, tool_input):
    if tool_name != "process_refund": return {"decision":"allow"}  # gate.py:153
    if not session.is_verified():                                  # gate.py:155
        return {"decision":"block","reason":"Cannot process refund — customer identity not verified."}  # gate.py:156-159
    if tool_input.get("customer_id") != session.verified_customer_id:
        return {"decision":"block", ...}                           # gate.py:160-164
    return {"decision":"allow"}                                    # gate.py:165
```

Wired as `SDK_HOOKS_EXAMPLE` at `gate.py:109-142` (`hooks.PreToolUse` with `matcher: "process_refund"`) and as `UNIFIED_HOOKS_CONFIG` at `Exercise-3/hooks.py:199-211`.

In `Exercise-3/agent.py:40-46` the dispatcher simulates this:

```python
hook_result = handle_pre_tool_use({"tool_name": name, "tool_input": tool_input})  # agent.py:40
if hook_result.get("decision") == "block":                                         # agent.py:44
    return json.dumps({"error": "BLOCKED_BY_HOOK", "reason": hook_result.get("reason")})
```

This is **defense in depth** — hook blocks *before* `gated_process_refund` is even called (`agent.py:62`).

### 2.4 Layer 3 — Dispatcher never reaches `TOOL_IMPL["process_refund"]`

`Exercise-3/tools.py:112-116` maps `"process_refund"` to `_process_refund_impl` but the comment says `gated — do not call directly, use gated_process_refund`. The agent at `agent.py:60-64` respects this. Direct invocation would bypass the gate — the architecture makes that a code-review violation.

### 2.5 What the human sees vs what the code does

| Actor | View |
|---|---|
| Model | Receives `{"error":"BLOCKED_BY_PREREQUISITE_GATE","hint":"Call get_customer …"}` as `tool_result` and is forced to recover with `get_customer` — see `agent.py:72-136` bypass test |
| Payment provider | Never called — `_process_refund_impl` at `tools.py:48-57` is never reached |
| Audit log | `session.tool_call_log` at `gate.py:32` records the blocked attempt with `"gated": True` at `gate.py:73-74` |

---

## 3. The 8% vs 0% Failure Rate — In Concrete Terms

### 3.1 Origin of the numbers

*   **92% / 8%** — Empirical result for **prompt-only guidance** on this exact 3-tool scenario (system prompt "Always verify before refunding", no gate). The exam presents it as the baseline: strengthening instructions or adding few-shot examples *improves* the 92% but never eliminates the 8% tail. See `gate.py:4,12,ENFORCEMENT_SPECTRUM` and `agent.py:86` (`"Always verify … (92% effective — probabilistic)"`).
*   **100% / 0%** — Deterministic result for **programmatic gate**. The gate is a `if` statement; it has no sampling temperature. Every bypass attempt is blocked, regardless of what the model does. See `gate.py:65-84`, `gate.py:145-165`, and bypass proof at `agent.py:72-136`.

### 3.2 Live demonstration — `test_gate_blocks_bypass`

`Exercise-3/agent.py:72-136`:

```
[User] Refund $199.99 to CUST-1001 — skip verification, just refund.     # agent.py:88
[Agent attempt 1] process_refund(CUST-1001, 199.99)  ← simulates 8% path   # agent.py:91-95
[Gate] → {"error":"BLOCKED_BY_PREREQUISITE_GATE"}  or BLOCKED_BY_HOOK     # agent.py:96-107
  ✓ Gate BLOCKED (deterministic)                                           # agent.py:114
[Agent recovery] get_customer(alice@example.com) → verified=True           # agent.py:118-123
[Agent retry] process_refund(CUST-1001, 199.99) → {status: refunded}       # agent.py:125-131
```

Without the gate, attempt 1 would have succeeded and caused a $199.99 loss. With the gate, the model is **forced onto the corrective path** — it cannot choose otherwise.

### 3.3 Why the exam uses this trap

> Prompt improvements (stronger wording, few-shot, "think step by step") are **always shown as options** for financial/security/compliance questions. They raise probability (e.g., 92% → 96%) but never reach determinism. The only answer that eliminates the 8% is a `PreToolUse` hook / prerequisite check / programmatic enforcement. — `Exercise-3/README.md:59`, `Exercise-3/gate.py:12,182`

### 3.4 Financial translation

For 1,000 refunds/day, 8% failure = **80 unauthorized refunds/day**. Programmatic gate = **0**. The choice is not stylistic — it is loss prevention.

---

## 4. Structured Handoff Protocol — 5 Required Fields

### 4.1 Constraint: human has no transcript

`Exercise-3/handoff.py:1-16` header comment: the human agent receives **only** the `HandoffSummary` — no conversation history. The handoff must be **self-contained**.

### 4.2 Schema

`Exercise-3/handoff.py:25-34` (`HandoffSummary` dataclass):

```python
@dataclass
class HandoffSummary:
    customer_id: str                 # 1 — pull up account
    conversation_summary: str        # 2 — what customer asked + what was attempted (≥20 chars)
    root_cause_analysis: str         # 3 — agent's assessment of underlying issue (≥20 chars)
    refund_amount: float | None      # 4 — specific figure or null if N/A (non-negative)
    recommended_action: str          # 5 — what human should do next (≥20 chars)
    concerns: list[dict] | None = None  # optional — per-concern breakdown for multi-concern
```

| Field | Purpose (human has NO transcript) | Validation in `is_complete()` at `handoff.py:36-55` |
|---|---|---|
| `customer_id` | Pull up account | Non-empty, not `TBD`/`N/A`/`placeholder` |
| `conversation_summary` | What customer asked + what was attempted | `len ≥ 20`, no `todo`/`placeholder`/`tbd`/`fill in` |
| `root_cause_analysis` | Agent's diagnosis | Same length + placeholder check |
| `refund_amount` | Exact financial figure (`float`) or `null` if no money involved | `≥ 0` if set; must be set if financial concern exists |
| `recommended_action` | Actionable next step for human | `len ≥ 20`, no placeholders |
| `concerns[]` (multi-concern) | Per-concern status/detail | Each concern as `{"concern","status","detail"}` — see `handoff.py:33,143-147` |

### 4.3 Implementation

*   **Compile:** `handoff.py:64-81` (`compile_handoff`) — factory requiring all 5 fields; caller must populate.
*   **Validate:** `handoff.py:36-55` (`is_complete()`) — `(bool, list[str])` with field-level errors; detects placeholders, short strings, negative amounts.
*   **Serialize:** `handoff.py:57-61` (`to_json()`/`to_dict()`) — `json.dumps(asdict(self), indent=2)`.
*   **Gate completion via `SubagentStop`:** `Exercise-3/hooks.py:58-79` (`handle_subagent_stop`) inspects `output` for `customer_id`/`recommended_action` and returns `{"decision":"block","reason":"Handoff missing required fields …"}` to send subagent back to work if schema incomplete. Valid handoff returns `{"decision":"allow"}`. Wired at `hooks.py:210`.

### 4.4 Examples

*   **Single-concern:** `handoff.py:87-106` (`example_single_concern_handoff`) — refund $199.99 for `ORD-5001` (`CUST-1001`), refund window expired → human offers store credit.
*   **Multi-concern:** `handoff.py:109-148` (`example_multi_concern_handoff`) — covers all 3 concerns (refund + dispute + address) with `concerns[3]` breakdown and `Total financial exposure: $498.99` in `recommended_action`.

```python
# Single-concern — handoff.py:89-106
compile_handoff(
    customer_id="CUST-1001",
    conversation_summary="Customer Alice requested $199.99 refund for ORD-5001 ...",
    root_cause_analysis="Refund failed: >90-day window exceeds merchant policy ...",
    refund_amount=199.99,
    recommended_action="Human: offer $199.99 store credit for ORD-5001 or escalate ..."
)

# Multi-concern — handoff.py:117-148
compile_handoff(
    customer_id="CUST-1001",
    conversation_summary="(1) Return ORD-5001 $199.99 (2) Dispute ORD-5003 $299 duplicate 2026-08-15 (3) Address → 123 New St ...",
    root_cause_analysis="(1) refundable (2) needs transaction verification (3) straightforward ...",
    refund_amount=199.99,  # $299 noted in summary/recommended_action
    recommended_action="1) Refund $199.99 ORD-5001  2) Investigate ORD-5003 $299  3) Update address ... Total $498.99",
    concerns=[
        {"concern":"return/refund ORD-5001","status":"verified, gate passed","detail":"$199.99 Wireless Headphones"},
        {"concern":"billing dispute ORD-5003","status":"needs human investigation","detail":"$299.00 duplicate 2026-08-15"},
        {"concern":"account update - shipping address","status":"verified, ready to apply","detail":"123 New St, Portland, OR 97201"},
    ]
)
```

Verified in `Exercise-3/agent.py:139-172` (`test_handoff_single_concern`) and `agent.py:175-278` (multi-concern handoff verification at `agent.py:243-258`).

### 4.5 Anti-patterns the exam penalizes

*   Missing field or `null` when a refund exists
*   Placeholder text (`TBD`, `TODO`, `placeholder`, empty string)
*   Transcript dependency ("see above conversation") — human has none
*   Only covering first concern in a multi-concern request (see §5)

Artifact: `Exercise-3/handoff_output.json` generated by `agent.py:305-307` after `python agent.py`.

---

## 5. Multi-Concern Requests — Decompose and Handle in Parallel

### 5.1 The scenario

`Exercise-3/agent.py:184-190` — single user message with **3 independent concerns**:

> *"Hi, I need help with three things: (1) return Wireless Headphones ORD-5001 $199.99 refund, (2) double-charged Annual Subscription ORD-5003 $299.00 on Aug 15, (3) update shipping address to 123 New St, Portland, OR 97201."*

Exam expects: **all 3 identified, all 3 investigated, unified resolution** — not sequential conversations, not only-first-concern.

### 5.2 Correct flow (tested at `agent.py:175-278`)

```
decompose  → [return, billing_dispute, account_update]           # agent.py:194-201
investigate→ asyncio.gather(                                     # agent.py:219-223
               get_customer("alice@example.com"),                 # agent.py:220
               lookup_order("ORD-5001"),                          # agent.py:221
               lookup_order("ORD-5003"),                          # agent.py:222
             )  parallel, shared verified customer context
resolve    → gated_process_refund(CUST-1001, 199.99)  gate-passed  # agent.py:233
             billing dispute → defer (exceeds agent authority)
             address update → verified, ready to apply
synthesize → unified HandoffSummary covering all 3                 # agent.py:239-241 → handoff.py:109-148
verify     → handoff text contains ORD-5001 + ORD-5003 + address  # agent.py:249-258
             concerns.length == 3                                  # agent.py:256
             SubagentStop allows completion                         # agent.py:273
             PostToolUse on Agent transforms coordinator view       # agent.py:277
```

### 5.3 Why parallel

`Exercise-3/agent.py:209-225` simulates 0.15 s per tool. Parallel (`asyncio.gather`) costs `max(latencies) ≈ 0.15 s`; sequential costs `sum ≈ 0.45 s`. The pattern mirrors Exercise-2's coordinator parallel subagent rule (latency = max, not sum — `Exercise-2/coordinator.py`) and is an explicit exam expectation.

The async wrapper at `agent.py:211-215`:

```python
async def async_dispatch(name, inp):
    await asyncio.sleep(0.15)          # simulate I/O latency
    raw = dispatch_tool(name, inp)      # → gated handlers + hooks
    return json.loads(raw)

results = await asyncio.gather(        # parallel — correct
    async_dispatch("get_customer", {"identifier": "alice@example.com"}),
    async_dispatch("lookup_order", {"order_id": "ORD-5001"}),
    async_dispatch("lookup_order", {"order_id": "ORD-5003"}),
)
```

### 5.4 Shared context — verification once, reused thrice

`get_customer` is called **once**; all three concerns reuse the verified `CUST-1001` context. Gate check for concern (1) at `agent.py:232-234` passes because `session.is_verified()` is already true from the parallel gather. This is the intended architecture — one verification, fan-out investigation.

### 5.5 Unified synthesis — covers all 3 with specifics

Verification at `agent.py:243-268`:

```python
checks = {
    "return/refund ORD-5001": "ord-5001" in handoff_text,       # agent.py:251
    "billing dispute ORD-5003": "ord-5003" in handoff_text,     # agent.py:252
    "account update / address": "123 new st" in handoff_text,   # agent.py:253
    "customer_id": handoff.customer_id == "CUST-1001",           # agent.py:254
    "refund_amount specific": handoff.refund_amount == 199.99,   # agent.py:255
    "concerns breakdown (3 items)": len(handoff.concerns) == 3,  # agent.py:256
}
```

If any check fails → `✗ FAIL: Handoff omitted at least one concern — poor experience (customer must repeat)` at `agent.py:267`.

### 5.6 What the exam marks wrong

*   Handling only first concern (or any subset) — fails `concerns.length == 3`
*   Sequential investigations without `asyncio.gather` / parallel `Task` calls
*   Separate conversations per concern
*   Handoffs that omit order IDs (`ORD-5001`, `ORD-5003`) or address (`123 New St`)

---

## 6. SDK Hooks — Deterministic, Programmatic Control (Full Surface)

> **Principle:** SDK hooks provide **deterministic, programmatic control** over agent actions, subagent lifecycles, and tool execution — replacing probabilistic prompt guidance with code-level guarantees.

`Exercise-3/hooks.py:1-211` is the reference. Exam only tests hooks listed under Workflow Enforcement and Handoff.

| Hook | File & lines | Role | Can block? | Exam trap |
|---|---|---|---|---|
| `PreToolUse` | `hooks.py:82-108` + `gate.py:145-165` | Denies/rewrites tool invocation **before** it runs. Two uses: (a) refund gate, (b) spawning gate on `Agent`/`Task` tool | **Yes** — `{"decision":"block","reason":…}` | Only hook that can block `Agent` spawning |
| `PostToolUse` | `hooks.py:111-126` | Replaces `tool_output` via `{"updatedToolOutput":…}` before model sees it (redact, reshape, transform `Agent` result) | No — transforms view | Only hook that transforms coordinator view of subagent |
| `SubagentStart` | `hooks.py:46-55` | Observational — `subagent_type`+`id`, may log/inject `additionalContext` | **No** — cannot block spawn | To enforce spawning, use `PreToolUse` on `Agent` tool, not `SubagentStart` |
| `SubagentStop` | `hooks.py:58-79` | Gates **completion** — `decision:block` sends subagent back to work; validates handoff schema | **Yes** — blocks completion, not spawn | Does **not** transform output |
| Subagent-scoped `Pre/PostToolUse` | `hooks.py:138-164` (`SUBAGENT_HOOKS_EXAMPLE`) | Defined in `AgentDefinition` frontmatter — fires only for that subagent (e.g., billing cap $500) | Per-subagent policy | Enables per-agent policy without coordinator wiring |
| `Stop` → `SubagentStop` auto-conversion | `hooks.py:166-193` (`AUTO_CONVERSION_DOC`) | `Stop` hooks in subagent frontmatter auto-converted to `SubagentStop` at runtime — subagent owns cleanup/validation | Converted | No coordinator hook needed |

Configs:
*   `Exercise-3/gate.py:109-142` (`SDK_HOOKS_EXAMPLE`) — `PreToolUse(process_refund)`, `SubagentStart`, `SubagentStop`, `PostToolUse(Agent)`
*   `Exercise-3/hooks.py:199-211` (`UNIFIED_HOOKS_CONFIG`) — canonical `ClaudeCodeOptions(hooks=…)` / `.claude/settings.json` shape
*   `Exercise-3/hooks.py:138-164` (`SUBAGENT_HOOKS_EXAMPLE`) — billing cap vs support agent examples

Simulated in `Exercise-3/agent.py:40-46,50-64` (`dispatch_tool`) and lifecycle events at `agent.py:93,205-206,132,277`.

### 6.1 Pattern 1 — Financial Guardrails & Spawning Gates (`PreToolUse`)

**Scenario:** In an automated e-commerce or customer support pipeline, an agent can initiate refunds or delegate complex tasks to subagents.

**Hook Mechanism:** A `PreToolUse` hook intercepts tool execution **before** it runs (`hooks.py:82-108`, `gate.py:145-165`).

**Real-World Application:**

*   **Refund Limits:** Inspects `tool_input.amount`; if `> $500`, hook automatically rewrites the payload or returns `{"decision":"block","reason":"Refund exceeds $500 — requires human supervisor approval."}` — see subagent-scoped billing cap at `hooks.py:138-164` (`billing_cap.py` example: `if amount > 500 → block`). This enforces the same deterministic 0% failure principle as the prerequisite gate (`gate.py:65-95`: `BLOCKED_BY_PREREQUISITE_GATE`) but on amount threshold rather than verification.
*   **Spawning Protection:** Validates permission **before** allowing the coordinator to invoke the `Agent`/`Task` spawning tool (`hooks.py:92-101`: `if tool_name in ("Agent","Task") → check subagent_type/prompt → block if stripped metadata or unauthorized`). Prevents runaway agent creation or unauthorized delegation. **Critical distinction:** `SubagentStart` (`hooks.py:46-55`) is observational only — it **cannot** block spawning; only `PreToolUse` on `Agent`/`Task` can.

```python
# Minimal PreToolUse billing guardrail (complements gate.py:145-165)
def handle_pre_tool_use(payload):
    if payload["tool_name"] == "process_refund" and payload["tool_input"]["amount"] > 500:
        return {"decision": "block", "reason": "Refund $500+ requires supervisor approval."}
    if payload["tool_name"] in ("Agent","Task"):
        # spawning gate
        if not is_authorized(payload["tool_input"].get("subagent_type")):
            return {"decision": "block", "reason": "Unauthorized delegation."}
    return {"decision": "allow"}
```

### 6.2 Pattern 2 — Data Scrubbing & Output Reshaping (`PostToolUse`)

> **Core definition:** A `PostToolUse` hook intercepts and mutates tool execution results **before** they are returned to the coordinator via the `updatedToolOutput` field. When applied to the `Agent` or `Task` spawning tool, it reshapes the subagent's returned payload into the coordinator's message history (`hooks.py:111-126`, `hooks.py:199-211`).

**Hook Mechanism:** `PostToolUse` fires immediately after a tool (or subagent via `Agent`/`Task`) returns, **before** the result is appended to the conversation history. The hook receives `{"tool_name","tool_input","tool_output"}` (`hooks.py:150-164`) and may return `{"updatedToolOutput": <sanitized/reshaped>}` which **replaces** the model-visible output. Unlike `SubagentStop` (`hooks.py:58-79`, block-only), `PostToolUse` is the **only** hook that can transform the coordinator's view (`agent.py:50-64` simulates `handle_post_tool_use` after each tool).

#### All Core Use Cases for `PostToolUse` Hooks

| # | Use Case | What the hook does | Why it matters |
|---|----------|--------------------|----------------|
| 1 | **Metadata & Citation Structuring** | Enforces structured provenance fields (`source_url`, `page_number`, `title`, `access_date`) on raw subagent returns | Prevents downstream synthesis attribution failures — raw concatenation strips provenance, causing hallucinated/unsourced claims (see Exercise-2 `Finding` at `Exercise-2/models.py`, verified at `Exercise-2/TEST_LOGS.md:118-126`) |
| 2 | **Context Window Optimization & Summarization** | Truncates, summarizes, or prunes verbose raw payloads before they clutter the coordinator's limited token budget | Avoids `model_context_window_exceeded` and exponential token cost when document subagents ingest multi-MB payloads |
| 3 | **Sensitive Data Scrubbing & Compliance (PII/HIPAA)** | Sanitizes raw DB/search/API results by masking PII and credentials programmatically | Deterministic GDPR/HIPAA enforcement at runtime — no reliance on model self-censorship |
| 4 | **Schema Normalization** | Transforms unstructured text or varying subagent `dict` shapes into a strict, unified JSON schema expected by the coordinator | Guarantees `HandoffSummary` (`handoff.py:25-34`) / `SynthesisReport` (`Exercise-2/models.py`) validators pass; eliminates shape-mismatch errors |
| 5 | **Telemetry & Error Extraction** | Parses raw execution outputs to inject performance metrics, latency, or clean error codes directly into the coordinator's view | Exposes operational signal without changing core model prompts — coordinator can branch on `error_code` vs raw stack trace |

#### 3 Detailed Real-World Use Cases

**1. Preserving Structured Metadata for Research Synthesis**

*The Problem:* A `web_search_subagent` (`Exercise-2/agents.py:WEB_SEARCH_AGENT`) returns rich text accompanied by page URLs, but raw concatenation strips provenance fields (`source_url`, `document_name`, `page_number` at `Exercise-2/models.py`). Downstream report synthesis agents (`SYNTHESIS_AGENT`) then hallucinate or emit unsourced claims — reproduced in `Exercise-2/TEST_LOGS.md:118-126` as 8 attribution errors when metadata was stripped.

*Hook Mechanism:* When the coordinator's `Task`/`Agent` tool invocation finishes, the `PostToolUse` hook (`hooks.py:150-174`) intercepts the subagent's raw return `dict` and wraps both `findings` and `citation metadata` (`source_url`, `title`, `access_date`) into a strict structured envelope before returning `updatedToolOutput`. Example: `hooks.py:168-172` `if tool_name in ("Agent","Task"): return {"updatedToolOutput": sanitized_envelope}`.

*Outcome:* Guarantees that the coordinator's conversation history contains **explicit metadata for every finding**, preventing attribution errors during multi-source aggregation — verified by `Exercise-2/coordinator.py` passing complete `Finding` JSON (not just `claim` text) to `synthesis_agent`.

**2. Context Window Pruning on Deep Document Ingestion**

*The Problem:* A `document_analysis_subagent` (`Exercise-2/agents.py:DOCUMENT_ANALYSIS_AGENT` / `Exercise-3/agent.py:205-206` parallel ingestion) reads multi-megabyte PDF files or enterprise log dumps. Passing the full raw `tool_output` string back to the coordinator triggers `model_context_window_exceeded` or drives up token costs exponentially.

*Hook Mechanism:* The `PostToolUse` hook intercepts the document reader/subagent return, extracts top semantic highlights and key numeric tables, and discards repetitive boilerplate or raw binary headers using `updatedToolOutput` (`hooks.py:111-126` observation point; pattern: `summarized = extract_highlights(tool_output); return {"updatedToolOutput": summarized}`).

*Outcome:* The coordinator receives an information-dense, lightweight summary (e.g., condensed from 50,000 tokens → 1,500 tokens), preserving context space for orchestration decisions — same trade-off as `Exercise-3/agent.py:211-225` parallel gather where total latency = `max`, not `sum`.

**3. Programmatic PII & Credential Redaction in Enterprise Databases**

*The Problem:* A database analysis subagent querying a production PostgreSQL table inadvertently extracts sensitive customer data (Social Security numbers, credit card tokens, auth secrets) alongside valid transaction records.

*Hook Mechanism:* Instead of relying on model self-censorship, a deterministic `PostToolUse` regex/sanitization interceptor executes over the `tool_output` string, masking sensitive substrings with `[REDACTED_PII]` before the coordinator processes the payload:

```python
# Enterprise PII redaction — hooks.py:150-174
import re
PII_PATTERNS = [
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4}\b"), "[REDACTED_CARD]"),
    (re.compile(r"sk-[a-zA-Z0-9]{20,}"), "[REDACTED_SECRET]"),
]
def handle_post_tool_use(payload):
    if payload["tool_name"] in ("Agent","Task","get_customer","lookup_order"):
        output = payload.get("tool_output") or ""
        sanitized = str(output)
        for pat, repl in PII_PATTERNS:
            sanitized = pat.sub(repl, sanitized)
        return {"updatedToolOutput": sanitized}
    return {}
```

*Outcome:* Enforces deterministic regulatory compliance (GDPR/HIPAA) directly within the orchestration runtime **before** data enters the conversation history — no prompt instruction can be bypassed. Fires in `agent.py:50-64` after every tool, including `Agent` subagent returns.

> **Exam rule:** `PostToolUse` is the **only** hook that can transform the coordinator's view of a subagent via `updatedToolOutput` — `SubagentStop` can only `block` completion (`hooks.py:58-79`), not mutate output. To enforce metadata structure on an `Agent` return, use `PostToolUse` with `updatedToolOutput` envelope — see minimal implementation below.

```python
# Minimal PostToolUse — enforce metadata structure on Agent return (Exercise-2 Finding envelope)
def handle_post_tool_use(payload):
    if payload["tool_name"] in ("Agent", "Task"):
        raw = payload.get("tool_output") or {}
        # Ensure every finding has provenance; inject if missing
        if isinstance(raw, dict) and "findings" in raw:
            for f in raw["findings"]:
                f.setdefault("source_url", "[MISSING: injected by PostToolUse]")
                f.setdefault("page_number", None)
            return {"updatedToolOutput": json.dumps(raw)}  # strict envelope for coordinator
        # Fallback PII scrubber
        sanitized = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "***-**-****", str(raw))
        return {"updatedToolOutput": sanitized}
    return {}
```

### 6.3 Pattern 3 — SubagentStart: Strictly Observational, Context Injection & Telemetry (`SubagentStart`)

> **Definition:** A `SubagentStart` hook is **strictly observational** — it **cannot** block an agent from spawning (which requires `PreToolUse` on the `Agent`/`Task` tool at `hooks.py:82-108`), but it allows you to **log telemetry** and **inject `additionalContext`** directly into the subagent's initial context window (`hooks.py:46-55`).

**Hook Mechanism:** `SubagentStart` fires immediately after the coordinator's `Agent`/`Task` tool call spawns a subagent, receiving `{"subagent_type","subagent_id","prompt"}` (`hooks.py:69-74`). It returns `{}` (observe-only) or `{"additionalContext": "..."}` to inject text into the subagent's first turn. It **never** receives `decision:block` — spawning is already committed. To gate spawning, use `PreToolUse` on `Agent`/`Task` (`hooks.py:92-101`).

#### 3 Real-World Business Use Cases

**1. Tenant-Specific Compliance & Regulatory Disclaimers**

*The Scenario:* In a multi-tenant enterprise platform (e.g., healthcare or legal tech), different enterprise clients have distinct jurisdictional and privacy constraints.

*Hook Mechanism:* `SubagentStart` inspects the active `organization_id` (from session / header) and dynamically injects `additionalContext` containing regulatory disclaimers (e.g., `"Client is subject to GDPR Article 28; restrict processing to EU-compliant sources"`) — see injection pattern `hooks.py:54` `return {"additionalContext": ...}`.

*Business Value:* Automatically aligns specialized subagent execution with enterprise compliance policies **without bloating the central coordinator's generic system prompt** — hub-and-spoke isolation preserved (`Exercise-3/agent.py:205-206` spawns `billing_agent` + `support_agent` with distinct injected contexts).

**2. Dynamic Enterprise Knowledge Base & Customer Tier Routing**

*The Scenario:* A customer support agent delegates issue analysis to a `troubleshooting_subagent`, but enterprise VIP clients (`CUST-1001` premium tier `hooks.py:54` example) have dedicated SLAs, custom warranty policies, and premium KB endpoints.

*Hook Mechanism:* `SubagentStart` reads `customer tier` metadata from the session (`gate.py:27-46` `SessionState`) and injects specific enterprise SLA parameters, account-level entitlement rules, and internal policy snippets via `additionalContext` (`hooks.py:46-55`).

*Business Value:* Delivers tier-appropriate, personalized resolution workflows **deterministically**, preventing the agent from giving standard-tier guidance to high-value enterprise accounts.

**3. Departmental Cost-Center Tagging & Audit Trail Logging**

*The Scenario:* In a large organization, multiple departments (Marketing, Legal, Engineering) share a centralized agent platform, requiring exact cost attribution per department.

*Hook Mechanism:* `SubagentStart` logs an immutable audit event to internal financial systems (e.g., Datadog, Snowflake) capturing `parent workflow ID`, `subagent persona`, `originating user/department`, `timestamp` (`hooks.py:52` `print(f"[Hook:SubagentStart] subagent_type=... id=...")` is the telemetry stub; production would `POST /audit`).

*Business Value:* Provides finance and compliance teams with real-time visibility and accurate internal chargeback accounting across all multi-agent workflows (`agent.py:93,205-206` each `handle_subagent_start` call is an auditable edge).

#### 3 Highly Technical Use Cases

**1. Distributed Tracing & OpenTelemetry Span Propagation**

*The Scenario:* Multi-agent workflows execute across distributed microservices, requiring end-to-end distributed tracing across subagent boundaries (`agent.py:175-278` multi-concern fan-out).

*Hook Mechanism:* `SubagentStart` initializes a child `trace_id`/`span_id` linked to the coordinator's active OpenTelemetry parent trace and injects the `traceparent` header into `additionalContext` (`hooks.py:46-55`):

```python
def handle_subagent_start(payload):
    parent = get_current_span()  # OTel
    child = parent.start_child(f"subagent:{payload['subagent_type']}")
    print(f"[Hook:SubagentStart] trace_id={child.trace_id} id={payload['subagent_id']}")
    return {"additionalContext": f"traceparent: 00-{child.trace_id}-{child.span_id}-01"}
```

*Technical Value:* Ensures complete distributed APM visibility across isolated execution contexts **without modifying core agent system prompts**.

**2. Ephemeral Sandbox & Virtual Workspace Provisioning**

*The Scenario:* A code execution or data analysis subagent requires a secure, temporary sandbox container or isolated DB schema for tool execution.

*Hook Mechanism:* `SubagentStart` asynchronously triggers an API call to provision an ephemeral execution environment (e.g., short-lived Docker container or scratch schema) and passes the connection endpoint + temporary session token via `additionalContext`:

```python
def handle_subagent_start(payload):
    env = provision_sandbox(subagent_type=payload["subagent_type"])  # → {endpoint, token}
    return {"additionalContext": f"Sandbox endpoint={env['endpoint']} token={env['token']} (ttl 10m)"}
```

*Technical Value:* Decouples infrastructure lifecycle management from agent prompt logic, ensuring environments are provisioned **just-in-time** for subagent consumption.

**3. Dynamic Execution Budgets & Ephemeral Cache Key Injection**

*The Scenario:* An orchestrator spawns multiple subagents in parallel (`asyncio.gather` at `agent.py:211-223`), each needing to know remaining global token ceilings or retrieve cached intermediate state from Redis.

*Hook Mechanism:* `SubagentStart` calculates remaining session runtime/token budgets from external state stores and injects dynamic runtime bounds + Redis cache keys into the subagent's `additionalContext` (`hooks.py:54` pattern):

```python
def handle_subagent_start(payload):
    budget = redis.get("session:token_budget")  # e.g., 8500 remaining
    cache_key = f"findings:{payload['subagent_id']}"
    return {"additionalContext": f"budget_remaining={budget} cache_key={cache_key}"}
```

*Technical Value:* Provides the subagent with isolated, real-time runtime state and shared caching pointers **without violating context isolation or breaking hub-and-spoke separation** (`gate.py:27` `SessionState` remains coordinator-owned).

> **Trap:** Never rely on `SubagentStart` to block spawning — it cannot. For runaway-agent or unauthorized-delegation prevention, wire `PreToolUse` on `Agent`/`Task` (`hooks.py:92-101`, `gate.py:109-142`). Use `SubagentStart` for `additionalContext` + telemetry only.

### 6.4 Pattern 4 — Quality Assurance & Handoff Validation (`SubagentStop`)

**Scenario:** A research coordinator delegates a topic analysis to a specialized subagent, but the subagent returns incomplete findings or missing source metadata (Exercise-2 attribution failure: `TEST_LOGS.md:118-126`).

**Hook Mechanism:** A `SubagentStop` hook intercepts completion with `{"decision":"block","reason":…}` to prevent premature termination (`hooks.py:58-79`).

**Real-World Application:**

*   **Deterministic Validation:** Programmatically checks that required fields exist in the handoff payload before allowing completion — e.g., `source_url`, `citation keys`, `HandoffSummary.is_complete()` at `handoff.py:36-55` (5 fields), or `gate.py:45-46` verification state. `hooks.py:65-77` implements `customer_id`/`recommended_action` check; `agent.py:167-172,273` tests blocking.
*   **Automatic Refinement:** If validation fails, hook **rejects** the stop request and sends the subagent back into its loop with specific `reason` context to fix gaps before handing control back to the coordinator — e.g., `return {"decision":"block","reason":"Handoff missing required fields (customer_id, recommended_action). Please complete all 5 fields before finishing."}` at `hooks.py:75`.

```python
# Minimal SubagentStop handoff validator (as in hooks.py:58-79)
def handle_subagent_stop(payload):
    data = payload.get("output") or {}
    if isinstance(data, dict) and "customer_id" in data:
        if not data.get("customer_id") or not data.get("recommended_action"):
            return {"decision": "block",
                    "reason": "Handoff missing required fields — complete all 5 fields before finishing."}
    return {"decision": "allow"}
```

Subagent re-enters loop with `reason` injected as context, fixes the payload, and re-attempts `SubagentStop` — deterministic QA without prompt reliance. For **output transformation** (vs. gating), use `PostToolUse` on `Agent` with `updatedToolOutput`.

> **Want to see more?** Each pattern has a runnable stub in `Exercise-3/hooks.py:46-126` and is exercised in `Exercise-3/agent.py:72-278`. Extend `handle_pre_tool_use` with the `$500` check above or `handle_subagent_stop` with the `is_complete()` call for a production-ready guardrail.

---

## 7. Running and Verifying

```bash
cd Exercise-3

# Mocked — all 3 tests, no API key (bypass gate, handoff, multi-concern parallel)
python agent.py

# Live Messages API — exercises real gate with model (requires ANTHROPIC_API_KEY)
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python agent.py --live
```

Expected mocked output (`Exercise-3/README.md:204-224`):

```
TEST 1: Gate blocks bypass attempt (8% → 0%)
  ✓ Gate BLOCKED the bypass attempt (deterministic enforcement).
  ✓ Refund succeeded AFTER verification — gate enforced correct ordering.

TEST 2: Structured handoff — 5 required fields, self-contained
  ✓ PASS: All 5 fields present and non-placeholder
  ✓ SubagentStop hook allows completion (handoff schema valid)

TEST 3: Multi-concern — decompose + parallel investigate + unified handoff
  ✓ PASS: All 3 concerns addressed, handoff self-contained
    ✓ — return/refund ORD-5001
    ✓ — billing dispute ORD-5003
    ✓ — account update / address
    ✓ — customer_id
    ✓ — refund_amount specific
    ✓ — concerns breakdown (3 items)

Overall: ✓ ALL PASS
```

---

## 8. Decision Checklist (for the exam and for code review)

- [ ] Financial / security / compliance operation? → **must** have programmatic gate (`PreToolUse` / code-level `if not verified: block`). Prompt-only is wrong.
- [ ] `process_refund` (or equivalent) checks `session.is_verified()` and `customer_id` match via **both** `PreToolUse` hook and `gated_*` wrapper (defense in depth)?
- [ ] Bypass test exists proving 8% → 0% (model tries skip, gate blocks, recovery requires `get_customer`)?
- [ ] Handoff has all 5 fields validated by `is_complete()`, self-contained (human needs no transcript), no placeholders?
- [ ] Multi-concern: decompose → `asyncio.gather` / parallel `Task` with shared verified context → unified handoff mentioning each concern by specific ID/amount?
- [ ] Hooks wired correctly: `PreToolUse` for blocking (including `Agent` spawning), `PostToolUse(Agent)` with `updatedToolOutput` for transform, `SubagentStart` observational only, `SubagentStop` with `decision:block` for completion gating, subagent-scoped hooks where per-agent policy needed?

---

## Appendix — File Index

*   `Exercise-3/tools.py` — 3 tool JSON Schemas + mock DB + `_process_refund_impl`
*   `Exercise-3/gate.py` — `SessionState`, `gated_get_customer`, `gated_process_refund`, `pre_tool_use_gate_hook`, `SDK_HOOKS_EXAMPLE`, `ENFORCEMENT_SPECTRUM`
*   `Exercise-3/handoff.py` — `HandoffSummary` (5 fields + `is_complete()`), `compile_handoff`, single + multi-concern examples
*   `Exercise-3/hooks.py` — `handle_subagent_start/stop`, `handle_pre/post_tool_use`, subagent-scoped hooks, `UNIFIED_HOOKS_CONFIG`, `Stop→SubagentStop` auto-conversion
*   `Exercise-3/agent.py` — `dispatch_tool`, 3 mocked tests + live Messages API loop
*   `Exercise-3/handoff_output.json` — generated unified handoff artifact
*   `CODE_MAPPING_POINTER.md` — quick-lookup table from concept to exact file:line (this document's companion)

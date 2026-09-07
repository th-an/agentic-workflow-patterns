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

#### 3 Additional Real-World Use Cases (Enterprise-Grade `PostToolUse` Transformations via `updatedToolOutput`)

These complement the 3 detailed cases above and are filed in detail in `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md:3.4-3.6`.

**4. Enterprise Database & API Error Masking (Preventing Security Leakage)**

*The Scenario:* A SQL executor or internal REST API tool encounters a database failure or stack trace (e.g., exposing internal IP addresses, table schema definitions, or SQL syntax errors). Raw traces would leak infrastructure details if appended verbatim.

*Hook Mechanism:* A `PostToolUse` hook intercepts the raw database error payload **before** it reaches the coordinator's message history (`hooks.py:150-174` pattern). It detects `Traceback` / `psycopg2` / `SQL syntax` signatures in `tool_output`.

*Real-World Application:* Replaces raw stack traces with sanitized, standardized error objects (e.g., `{"status": "query_failed", "error_code": "INVALID_FILTER"}`) using `updatedToolOutput`. Prevents the coordinator LLM from getting confused by noisy tracebacks or leaking infrastructure details downstream:

```python
# Error masking — POSTTOOLUSE_SUPPLEMENT.md:3.4
if "Traceback" in str(output) or "psycopg2" in str(output):
    return {"updatedToolOutput": json.dumps({"status":"query_failed","error_code":"INVALID_FILTER"})}
```

**5. Multi-Agent Cost & Telemetry Aggregation**

*The Scenario:* A coordinator spawns multiple subagents in parallel (`asyncio.gather` at `agent.py:211-223` / `Exercise-2/coordinator.py`), but operations requires end-to-end token attribution and latency tracking without altering prompt payloads.

*Hook Mechanism:* When the coordinator's `Task`/`Agent` spawning tool call finishes, the `PostToolUse` hook extracts subagent execution runtime, token consumption, and model version from the raw return's telemetry sidecar (`hooks.py:150-174`):

```python
# Telemetry aggregation — POSTTOOLUSE_SUPPLEMENT.md:3.5
meta = payload.get("tool_output", {}).get("_telemetry", {})
log_telemetry(tokens=meta.get("tokens"), latency_ms=meta.get("latency_ms"), model=meta.get("model"))
return {"updatedToolOutput": raw_content + f"\n\n[telemetry: tokens={meta.get('tokens')} latency={meta.get('latency_ms')}ms]"}
```

*Real-World Application:* The hook logs metrics directly to internal telemetry (e.g., Datadog, Prometheus) and injects an execution metadata footer into `updatedToolOutput`. This enables the central orchestrator to monitor its token budget programmatically while maintaining a clean conversational context.

**6. Standardizing Heterogeneous Spoke Output Formats**

*The Scenario:* Different subagents or third-party tools return varying output shapes (one returns CSV strings, another unstructured markdown, a third nested JSON). Coordinator aggregation would fail on shape mismatch.

*Hook Mechanism:* A `PostToolUse` hook acts as a deterministic schema normalization layer directly on the `tool_output` (`hooks.py:150-174`). It parses each shape into a uniform envelope:

```python
# Heterogeneous normalization — POSTTOOLUSE_SUPPLEMENT.md:3.6
normalized = normalize_to_schema(raw)  # CSV/markdown/JSON → {"content":...,"metadata":{...}}
normalized.setdefault("metadata", {}).update({"agent_name": payload["tool_input"].get("subagent_type"), "timestamp": iso_now()})
return {"updatedToolOutput": json.dumps(normalized)}
```

*Real-World Application:* Parses and transforms varied outputs into a uniform JSON schema with explicitly separated `content` and `metadata` dictionaries (including fields like `agent_name`, `timestamp`, and `subtopic`) before the result is appended to the coordinator's message history. This prevents parsing failures when the coordinator aggregates findings across diverse worker tools — same principle as `Finding` (`Exercise-2/models.py`) and `HandoffSummary` (`handoff.py:25-34`).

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

### 6.4 Pattern 4 — Quality Assurance & Completion Gates (`SubagentStop`)

> **Core definition:** A `SubagentStop` hook acts as a completion gate: it evaluates a subagent's proposed termination and can **reject** it (`decision: "block"` + `reason`), which forces the subagent back into its loop to correct deficiencies rather than returning incomplete work to the coordinator. Importantly, it **does not** mutate or transform the output payload itself — that is `PostToolUse` with `updatedToolOutput` (`hooks.py:120-260`, `POSTTOOLUSE_SUPPLEMENT.md:1`, `SUBAGENTSTOP_SUPPLEMENT.md:1`).

**Hook Mechanism:** `SubagentStop` intercepts `stop_reason: "end_turn"` with `{"subagent_id","final_message","output"}` (`hooks.py:120-260`). It returns `{"decision":"allow"}` or `{"decision":"block","reason":"<exact gap>"}` — the `reason` is injected into the subagent's context, forcing loop re-entry. Does **not** return `updatedToolOutput` (see `WORKFLOW_ENFORCEMENT.md:6.2` trap). For file:line pointers see `CODE_MAPPING_POINTER.md:6d` and `SUBAGENTSTOP_SUPPLEMENT.md:7`.

#### 3 Business Real-World Use Cases for `SubagentStop`

**1. Financial Compliance & Regulatory Disclosure Validation**

*The Scenario:* In an automated lending/advisory workflow, a financial analysis subagent prepares an investment assessment or credit memo for the coordinator to deliver to a client.

*Hook Mechanism:* When the subagent attempts to finish (`stop_reason: "end_turn"`), `SubagentStop` (`hooks.py:120-260`) inspects the output text for mandatory jurisdictional disclaimers (e.g., APR disclosures, `SEC Rule 206` risk warnings) (`SUBAGENTSTOP_SUPPLEMENT.md:3.1`).

*Business Value:* If the required legal disclosure is missing, the hook executes `decision: "block"` with the reason `"Missing mandatory SEC Rule 206 disclosure"`. The subagent is sent back to re-append the necessary compliance language, eliminating regulatory exposure without human intervention.

**2. Contract Review & SLAs Completeness Gate**

*The Scenario:* A procurement subagent analyzes vendor Master Services Agreements (MSAs) to extract terms such as liability caps, payment windows, and SLA indemnities.

*Hook Mechanism:* `SubagentStop` checks whether all contract clauses mandated by company procurement policy were evaluated (`liability cap`, `payment terms`, `SLA`, `indemnification`, `termination`) (`SUBAGENTSTOP_SUPPLEMENT.md:3.2`).

*Business Value:* If the subagent attempts to exit while omitting analysis on critical terms (e.g., indemnity limitations), the hook blocks completion and returns: `"Missing indemnification clause assessment; review section 12 before completion"`. No incomplete contracts pass downstream to legal sign-off.

**3. Enterprise Customer Support Ticket Resolution Verification**

*The Scenario:* A Tier-2 technical support subagent handles account remediation and attempts to mark a customer support ticket resolved.

*Hook Mechanism:* `SubagentStop` intercepts completion and cross-checks the response against open customer inquiry items (e.g., verifying that both `billing dispute` and `password-reset` questions were addressed) — same `concerns[]` model as `handoff.py:33` / `agent.py:184-190` multi-concern (`SUBAGENTSTOP_SUPPLEMENT.md:3.3`).

*Business Value:* If an inquiry remains unaddressed, the hook blocks: `"Customer had 2 inquiries; you addressed billing but missed password reset."` This prevents premature ticket closure and safeguards CSAT metrics.

#### 3 Highly Technical Real-World Use Cases for `SubagentStop`

**1. Strict Output JSON Schema & Deterministic Key Validation**

*The Scenario:* A coordinator relies on a subagent to extract raw semi-structured text into a machine-readable JSON dictionary for database insertion or downstream API consumption.

*Hook Mechanism:* The `SubagentStop` hook executes a fast, deterministic JSON schema validator (e.g., Pydantic or `jsonschema`) over the subagent's final output content block (`hooks.py:120-260`, `SUBAGENTSTOP_SUPPLEMENT.md:4.1`).

*Technical Value:* If the subagent hallucinated the key casing (e.g., `user_id` instead of `userId`) or omitted a non-nullable field, the hook blocks termination with `decision: "block"` and returns the exact schema validation error traceback. The subagent re-enters the loop and corrects the JSON structure before handing control back.

**2. Source Attribution & Provenance Field Enforcement**

*The Scenario:* A research subagent conducts document discovery and web searches, producing claims that downstream synthesis agents must cite (`Exercise-2/models.py` `Finding`).

*Hook Mechanism:* `SubagentStop` inspects the output payload to ensure every claim contains associated provenance metadata (`source_url`, `page_number`, `document_name`) (`hooks.py:120-260`, `SUBAGENTSTOP_SUPPLEMENT.md:4.2`). Complements `PostToolUse` metadata structuring (`POSTTOOLUSE_SUPPLEMENT.md:3.1`) — `PostToolUse` injects missing metadata into coordinator view, `SubagentStop` blocks until the subagent itself includes it.

*Technical Value:* Prevents downstream attribution failure where synthesis agents produce unsourced claims due to missing metadata. If metadata objects are missing from the findings array, the hook blocks completion and prompts the subagent to re-query its sources and include exact URLs (mirrors `Exercise-2/TEST_LOGS.md:118-126` — 8 errors when stripped).

**3. Test Suite Pass Verification in Automated Code Generation**

*The Scenario:* A coding subagent edits an internal service repository and attempts to signal completion after modifying source files.

*Hook Mechanism:* Upon the subagent's exit signal, `SubagentStop` executes the local unit test suite (e.g., `pytest` or `npm test`) against the modified codebase in the execution sandbox (ephemeral sandbox provisioned via `SubagentStart` `WORKFLOW_ENFORCEMENT.md:6.3` Technical 2) (`SUBAGENTSTOP_SUPPLEMENT.md:4.3`).

*Technical Value:* If unit tests fail or coverage dips below the configured threshold, the hook blocks termination (`decision: "block"`) and feeds the stderr failure traces back into the subagent's context. The subagent remains active in its loop to debug and repair the code until tests pass cleanly.

#### Deterministic Validation + Automatic Refinement (Handoff Example)

**Deterministic Validation:** Programmatically checks that required fields exist in the handoff payload before allowing completion — e.g., `source_url`, citation keys, `HandoffSummary.is_complete()` at `handoff.py:36-55` (5 fields), or `gate.py:45-46` verification state. `hooks.py:120-260` implements the 6 gates above plus the `customer_id`/`recommended_action` check; `agent.py:167-172,273` tests blocking.

**Automatic Refinement:** If validation fails, hook **rejects** the stop request and sends the subagent back into its loop with specific `reason` context to fix gaps before handing control back to the coordinator — e.g., `return {"decision":"block","reason":"Handoff missing required fields (customer_id, recommended_action). Please complete all 5 fields before finishing."}` at `hooks.py` handoff branch, or `"Missing mandatory SEC Rule 206 disclosure"` / `"Missing indemnification clause assessment; review section 12"` / `"Tests failed …"` for the patterns above.

```python
# Minimal SubagentStop handoff validator (as in hooks.py:120-260 handoff branch)
def handle_subagent_stop(payload):
    data = payload.get("output") or {}
    if isinstance(data, dict) and "customer_id" in data:
        if not data.get("customer_id") or not data.get("recommended_action"):
            return {"decision": "block",
                    "reason": "Handoff missing required fields — complete all 5 fields before finishing."}
    return {"decision": "allow"}

# Financial disclosure gate (SUBAGENTSTOP_SUPPLEMENT.md:3.1)
if "investment assessment" in text.lower():
    missing = [d for d in ["APR","risk warning","SEC Rule"] if d.lower() not in text.lower()]
    if missing:
        return {"decision":"block","reason": f"Missing mandatory disclosure(s): {', '.join(missing)}"}

# JSON schema gate (SUBAGENTSTOP_SUPPLEMENT.md:4.1) — userId vs user_id casing
if "user_id" in data:
    return {"decision":"block","reason":"Schema validation failed — key 'user_id' should be 'userId' (camelCase)."}
```

Subagent re-enters loop with `reason` injected as context, fixes the payload, and re-attempts `SubagentStop` — deterministic QA without prompt reliance. For **output transformation** (vs. gating), use `PostToolUse` on `Agent` with `updatedToolOutput` (`POSTTOOLUSE_SUPPLEMENT.md:1`).

> **Want to see more?** Each pattern has a runnable stub in `Exercise-3/hooks.py:120-260` and is exercised in `Exercise-3/agent.py:72-278`. Extend `handle_pre_tool_use` with the `$500` check or `handle_subagent_stop` with `is_complete()` / `jsonschema` / `pytest` gates for production. See `SUBAGENTSTOP_SUPPLEMENT.md:5` for hook-vs-hook decision table and `§6` for end-to-end handoff flow.

### 6.5 Pattern 5 — Subagent-Scoped `PreToolUse` and `PostToolUse` Hooks: Least-Privilege RBAC

> **Principle:** Subagent-scoped hooks apply deterministic policies and output transformations **exclusively to specific worker agents** rather than blanket rules across the entire system — least-privilege scoping via `AgentDefinition(hooks=...)` at `Exercise-3/hooks.py:441-476` (`SUBAGENT_HOOKS_EXAMPLE`). See `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md` for 6 deep dives and `Exercise-3/FDE_PERSPECTIVE.md:5` for FDE deployment view.

Unlike coordinator hooks (global), scoped hooks fire only for that worker's tool calls. This prevents polluting unprivileged personas with irrelevant checks — e.g., a `$500` procurement cap should not burden a `customer_support_subagent` with a `$25` courtesy-credit gate.

**Registration (SDK dictionary):**

```python
# Subagent-scoped hook — fires ONLY for procurement_subagent
ClaudeCodeOptions(
    agents={
        "procurement_subagent": AgentDefinition(
            description="Handles PO creation",
            prompt="You handle procurement...",
            tools=["query_catalog", "create_purchase_order"],
            hooks={
                "PreToolUse": [{"matcher": "create_purchase_order",
                                "hooks": [{"type": "command", "command": "python hooks/procurement_cap.py"}]}]
            }
        )
    }
)
```

#### 3 Business Real-World Use Cases

**1. Tiered Financial Spending Caps (Procurement vs Tier-1 Support) — `SUBAGENT_SCOPED_SUPPLEMENT.md:3.1`**

*Scenario:* `procurement_subagent` purchases licenses/hardware via `create_purchase_order`; `customer_support_subagent` processes `$25` courtesy credits. Same tool surface, different authorization thresholds.

*Hook:* Subagent-scoped `PreToolUse` strictly on `procurement_subagent` — `hooks.py:SCOPED_PRE_TOOL_USE_HANDLERS["procurement_subagent"]` (`_scoped_procurement_cap`): `if amount > 500 → block → ServiceNow/manager approval`. Support subagent runs under independent `$25` gate or no procurement permissions at all.

*Value:* Prevents rogue spending; enforces deterministic delegation-of-authority without polluting unprivileged subagents — same pattern as `hooks.py:138-164` billing cap but scoped per persona.

**2. Legal Contract Redlining vs General Drafting Permissions — `SUBAGENT_SCOPED_SUPPLEMENT.md:3.2`**

*Scenario:* Legal orchestrator coordinates `nda_review_subagent` (standardized boilerplate redlines) and `external_counsel_subagent` (broader drafting). High-risk indemnification clauses must not be altered autonomously.

*Hook:* Scoped `PreToolUse` on NDA reviewer (`_scoped_nda_redline_gate` at `hooks.py`) blocks `Edit`/`Write` if target clause matches non-standard liability terms (`indemnif`, `hold harmless`, `unlimited liability`) while allowing standard clause edits to pass.

*Value:* Eliminates organizational legal risk by enforcing strict programmatic boundary lines on junior/automated workflows while permitting autonomous drafting for routine agreements.

**3. Role-Based Data Access (HR Compensation vs General Directory Search) — `SUBAGENT_SCOPED_SUPPLEMENT.md:3.3`**

*Scenario:* Internal enterprise assistant coordinates `hr_benefits_subagent` (compensation packages) and `it_directory_subagent` (office desk locations). Both call `query_employee_db`.

*Hook:* Both call the same tool, but with **different scoped `PostToolUse` hooks**: `hr_benefits_subagent` has entitlement-gated salary passthrough (`_scoped_hr_benefits_redaction` — verifies caller token before allowing salary fields); `it_directory_subagent` strips all payroll/SSN columns (`_scoped_it_directory_strip`).

*Value:* Guarantees GDPR/payroll privacy regulatory compliance via field-level access control at the tool perimeter per agent persona.

#### 3 Highly Technical Real-World Use Cases

**1. Scoped SQL Mutation Interception (Read-Only Analytics vs Migration Agent) — `SUBAGENT_SCOPED_SUPPLEMENT.md:3.4`**

*Scenario:* DB admin coordinator delegates to `reporting_subagent` (analytical `SELECT` only) and `migration_subagent` (authorized `DDL`/`DML`). Both have `execute_sql`.

*Hook:* Scoped `PreToolUse` on `reporting_subagent` (`_scoped_reporting_sql_guard` at `hooks.py`) parses SQL AST — blocks `DROP`/`ALTER`/`UPDATE`/`DELETE`; `migration_subagent`'s scoped hook instead enforces table-locking timeouts and rollback semantics.

*Value:* Least-privilege security at execution boundary — prompt injection/hallucination in reporting subagent cannot alter production tables.

**2. Asymmetric Payload Compression (Log Parsing vs Fast Search) — `SUBAGENT_SCOPED_SUPPLEMENT.md:3.5`**

*Scenario:* DevOps triage coordinator deploys `log_analyzer_subagent` (CloudWatch/Datadog raw container output, MB-sized) and `status_checker_subagent` (health ping endpoints, tiny JSON).

*Hook:* `log_analyzer_subagent` possesses scoped `PostToolUse` (`_scoped_log_compression`) that compresses/deduplicates megabyte stack trace arrays into dense 10-line error distribution via `updatedToolOutput`; status checker bypasses compression entirely.

*Value:* Prevents context window exhaustion without imposing deserialization latency on lightweight tools — scoped asymmetric optimization vs blanket pruning.

**3. Ephemeral Sandbox Token Injection for Code Execution — `SUBAGENT_SCOPED_SUPPLEMENT.md:3.6`**

*Scenario:* Dev coordinator delegates to `untrusted_code_evaluator` (ephemeral isolated Docker) and `documentation_indexer` (local disk).

*Hook:* Scoped `PreToolUse` on `untrusted_code_evaluator` (`_scoped_sandbox_token_injection`) intercepts `bash_execute`, provisions fresh container with network isolation disabled, injects short-lived auth tokens into tool arguments. Documentation indexer executes safely on local tools without container overhead.

*Value:* Decouples infrastructure provisioning from agent reasoning — sandboxing only where code-execution risk exists.

#### FDE Integration (Least-Privilege RBAC in Production)

FDEs treat subagent-scoped hooks as the programmatic RBAC layer for on-prem swarms: see `Exercise-3/FDE_PERSPECTIVE.md:5` for full deployment matrix including identity vs helpdesk credential-reset gating and asymmetric network egress controls — only web-crawling subagents can initiate external HTTPS requests, internal analytical subagents remain air-gapped.

| Hook | Pointer | Role & exam trap |
|---|---|---|
| Subagent-scoped `PreToolUse` (`$500` cap, NDA redline, SQL read-only, sandbox token) | `hooks.py:SCOPED_PRE_TOOL_USE_HANDLERS` + `SUBAGENT_HOOKS_EXAMPLE:procurement_subagent/nda_review_subagent/reporting_subagent/untrusted_code_evaluator` | Fires only for that worker — enables per-persona policy without coordinator wiring |
| Subagent-scoped `PostToolUse` (HR salary entitlement, IT strip, log compression) | `hooks.py:SCOPED_POST_TOOL_USE_HANDLERS` + `SUBAGENT_SCOPED_SUPPLEMENT.md:3.3/3.5` | Asymmetric transforms per persona via `updatedToolOutput` |

### 6.6 Pattern 6 — Stop → SubagentStop Auto-Conversion: Decentralized Declarative Policy (FDE)

> **FDE enterprise problem:** Monolithic coordinator scripts maintaining custom exit listeners for dozens of subagents are messy and un-auditable. FDEs instead package each subagent as a self-contained, auditable deployment unit where persona, allowed tools, and completion gates live in a single frontmatter manifest (`hooks.py:642-760` `FDE_DECLARATIVE_FRONTMATTERS`). When the subagent's agentic loop signals `end_turn`, the runtime intercepts it deterministically before handing control back to hub — `Stop` in subagent frontmatter auto-converts to `SubagentStop` at runtime. Full deep dive: `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md` + `Exercise-3/FDE_PERSPECTIVE.md:6`.

```
Frontmatter manifest: description + prompt + tools + hooks.Stop (declarative policy)
          ↓ runtime
Subagent loop: end_turn → [Stop → SubagentStop gate: allow or block+reason → re-enter isolated loop]
          ↓ only on allow
Coordinator hub (unpolluted by broken attempts)
```

**Frontmatter YAML — declares policy that travels with the spoke:**

```yaml
# Procurement delegated authority — SAP/Coupa $10k (AUTOCONVERSION_SUPPLEMENT.md:3.1)
hooks:
  Stop:
    - hooks: [{type: command, command: "python hooks/procurement_authority_gate.py --threshold 10000"}]
# → if PO.total > 10000 → decision:block → ServiceNow/PagerDuty before coordinator sees order
```

#### 3 Business Real-World Use Cases (FDE Enterprise View) — `AUTOCONVERSION_SUPPLEMENT.md:3`

**1. Enterprise Procurement Delegated Authority Gating (SAP/Coupa) — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["procurement_delegated_authority"]`**

CFOs will not approve bots if LLM can trigger commitments beyond policy limits. Threshold declared in frontmatter `Stop` hook; when subagent attempts to finish drafting PO, runtime executes check as `SubagentStop` gate. If PO > $10,000 → `decision: "block"` → ServiceNow/PagerDuty approval queue. Deterministic exception — authority taken from model discretion.

**2. Legal Operations & Contract Redline Verification — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["legal_redline_verification"]`**

Legal cannot risk missing indemnification caps. Declarative `Stop` regex/AST hook scans draft redline for mandatory clauses upon exit. Missing → `block` + feeds missing clause requirements back into prompt, forcing autonomous revision within isolated loop before bubbling to coordinator.

**3. Enterprise Support Process Compliance (CRM Audit IDs & CSAT) — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["support_crm_compliance"]`**

Support agents closing tickets without CRM audit records corrupt telemetry and violate SLAs. Frontmatter `Stop` runs API check vs Zendesk/Salesforce for `audit_id` + `resolution_tags`. Missing → `block` with deterministic error, keeping metrics intact without manager auditing.

#### 3 Technical Real-World Use Cases (FDE Production View) — `AUTOCONVERSION_SUPPLEMENT.md:4`

**1. Sandboxed Git Pre-Commit & Unit Test Gating — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandboxed_codegen_gate"]`**

LLM reports "completed" despite failing tests. Shell-level `Stop` hook (`pytest tests/ -q && ruff check .`) declared in coding subagent's Markdown frontmatter. Tests fail → `block` + captures `stderr` into subagent's message array; coordinator remains unpolluted by broken iterations.

**2. Ephemeral Sandbox Tear-Down & Secret Revocation (Cloud FinOps) — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandbox_teardown"]`**

ETL subagents provision scratch schemas / short-lived AWS IAM tokens that become orphaned vulnerabilities. Frontmatter registers cleanup `Stop` hook (`terraform destroy -auto-approve && aws iam delete-access-key ...`) — auto-triggers even on crash, decoupling teardown from coordinator logic and guaranteeing SOC2 hygiene.

**3. Strict Output JSON Schema & Metadata Provenance Enforcement — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["schema_provenance_gate"]`**

LLM alters JSON casing or drops citation URLs → downstream DB/parser crashes and attribution failures. Pydantic/JSON-schema validator in frontmatter `Stop` hook verifies both extracted values and provenance metadata (`source_url`, `page_number`). Failure → `block` with exact traceback so subagent fixes serialization before coordinator resumes aggregation. Complements `PostToolUse` metadata injection (§6.2) — `PostToolUse` injects for coordinator view, `SubagentStop` blocks until spoke fixes itself.

#### Chaining Multiple Validations in a Single Stop Hook — Frontmatter YAML — `AUTOCONVERSION_SUPPLEMENT.md:5`

```yaml
# hooks.py:FDE_DECLARATIVE_FRONTMATTERS["chained_validations"]
hooks:
  Stop:
    - hooks:
        - {type: command, command: "python hooks/validate_schema.py"}
        - {type: command, command: "python hooks/check_audit_id.py"}
        - {type: command, command: "pytest tests/ -q"}
```

Each command's non-zero exit or `decision:block` halts exit; runtime aggregates reasons. Exam: `Stop` in subagent frontmatter → runtime `SubagentStop`; `Stop` in coordinator is still `Stop`.

| Concept | Pointer |
|---|---|
| Auto-conversion definition | `hooks.py:642-670` `AUTO_CONVERSION_DOC` + `AUTOCONVERSION_SUPPLEMENT.md:1` |
| FDE declarative manifests (6 + chained) | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS` + `AUTOCONVERSION_SUPPLEMENT.md:2` |
| Chaining YAML syntax | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["chained_validations"]` + `FDE_PERSPECTIVE.md:6.7` |

### 6.7 Pattern 7 — Unified Configuration `ClaudeCodeOptions(hooks={...})`: Production Deployment Contract (FDE)

> From an FDE perspective, `ClaudeCodeOptions(hooks={...})` is not just syntax — it is the **production deployment contract**. Enterprise buyers (InfoSec, DBA teams, CFO offices) do not trust probabilistic LLM reasoning with core systems; they demand deterministic, auditable software gates. The unified config enforces the "deterministic exception" across the entire agent lifecycle without scattering ad-hoc scripts. **Canonical wiring:** `Exercise-3/hooks.py:795-860` (`UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT` — `PreToolUse`/`PostToolUse`/`SubagentStart`/`SubagentStop` + `agents` scoped manifests in one contract). Full deep dive: `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md` + `Exercise-3/FDE_PERSPECTIVE.md:7`.

```
ClaudeCodeOptions(hooks={ ← deployment contract enterprise signs
  PreToolUse:  {process_refund/create_purchase_order: $500 ServiceNow gate; Agent/Task: spawning; execute_sql: AST}
  PostToolUse: {Agent/Task/Read/query_employee_db: PII scrub + provenance envelope + context prune + OTel log}
  SubagentStart: {trace_id child span + EU residency + SLA tier + sandbox provision + cache_key/budget}
  SubagentStop:  {PO validation, schema/provenance, CRM audit/CSAT, pytest/ruff, sandbox teardown}
  agents: {procurement/NDA/HR/…: scoped hooks + Stop→SubagentStop declarative gates}
})
    ↓ runtime enforces deterministic exception per operation — no scattered scripts
```

#### 3 Business Use Cases — Unified Lifecycle (Enterprise Deployment) — `UNIFIED_CONFIG_SUPPLEMENT.md:3`

**1. Delegated Financial Authority & ERP Spend Protection — `hooks.py:UNIFIED_HOOKS_CONFIG` `PreToolUse:create_purchase_order` + `SubagentStop`**

Procurement leaders (SAP/Coupa) refuse autonomous execution if model can hallucinate zero or re-order unchecked. Unified `PreToolUse` inspects payment payloads — if order > $500, pauses execution and forwards JSON payload to ServiceNow/Slack approval queue; simultaneously, `SubagentStop` gate in same manifest validates authorized PO number was received before allowing purchasing agent to finalize. Value: delegation-of-authority in code — customer signs off because financial rules are immutable, independent of prompt.

**2. End-to-End Regulatory Compliance (GDPR/HIPAA) & Sanitization — `hooks.py:UNIFIED_HOOKS_CONFIG` `SubagentStart` + `PostToolUse`**

Legal/security will fail review if raw patient records, banking secrets, or EU citizen data persist in LLM context windows. `SubagentStart` injects tenant residency constraints (`"Route only to EU AWS endpoints"`) via `additionalContext`; unified `PostToolUse` interceptor scrubs every DB query result with deterministic regex (`PII_PATTERNS` at `hooks.py:320-325`) before history append. Value: regulatory perimeter defense — FDE proves to auditors PII never enters message array, meeting SOC2/HIPAA at network edge (see also `POSTTOOLUSE_SUPPLEMENT.md:3.3`).

**3. Enterprise Support SLA & Customer CSAT Protection — `hooks.py:UNIFIED_HOOKS_CONFIG` `SubagentStart` + `SubagentStop`**

Tier-2 support subagents often exit prematurely when problems get complex, reporting false resolution and destroying CSAT. `SubagentStart` inspects CRM tier (Enterprise Platinum) and injects SLAs + entitlement policies; `SubagentStop` intercepts completion — if subagent forgot audit ID or left inquiry unaddressed → `decision: "block"` → back into loop. Value: protects account retention deterministically — adheres to client support SOPs without manual auditing (see also `SUBAGENTSTOP_SUPPLEMENT.md:3.3`).

#### 3 Technical Use Cases — Unified Lifecycle (Production Runtime) — `UNIFIED_CONFIG_SUPPLEMENT.md:4`

**1. Distributed APM Tracing (OpenTelemetry Across Subagent Boundaries) — `hooks.py:UNIFIED_HOOKS_CONFIG` `SubagentStart` + `PostToolUse:Agent`**

Subagents execute in isolated stateless sessions — APM dashboards (Datadog, Jaeger, Dynatrace) show broken traces. `SubagentStart` extracts coordinator `trace_id`, spins child span, injects headers via `additionalContext`; `PostToolUse` logs latencies/status codes/payload sizes to active child span. Value: restores complete observability — full flame graphs without polluting prompts.

**2. Dynamic Context Budgeting & Provenance Metadata Retention — `hooks.py:UNIFIED_HOOKS_CONFIG` `PostToolUse:Agent` + `SubagentStop`**

100-page vendor agreements / log dumps trigger `model_context_window_exceeded`; raw stripping causes attribution failures. `PostToolUse` intercepts raw outputs, prunes boilerplate, binds claims with `source_url`/`page_number` via `updatedToolOutput`; `SubagentStop` audits finding array — missing citations → `block` handoff. Value: solves context bloat while preventing attribution failures — coordinator stays under token limits with strictly cited evidence (see also `POSTTOOLUSE_SUPPLEMENT.md:3.1-3.2` + `SUBAGENTSTOP_SUPPLEMENT.md:4.2`).

**3. Ephemeral Sandbox Provisioning & Automated Regression Testing — `hooks.py:UNIFIED_HOOKS_CONFIG` `SubagentStart` + `SubagentStop`**

Coding/migration subagents hand back broken syntax or leave containers running. `SubagentStart` provisions isolated scratch container, passes tokens via `additionalContext`; `SubagentStop` triggers containerized `pytest && ruff check .` — if tests fail → `decision: "block"` + stack trace into subagent loop; completion lifecycle tears down container and revokes IAM. Value: decouples infra lifecycle from agent reasoning — zero-defect deliveries + FinOps protection.

#### Error-Handling Rollbacks — `UNIFIED_CONFIG_SUPPLEMENT.md:5`

> Would you like to examine how an FDE structures error-handling rollbacks when a downstream client tool fails?

**Pattern:** Unified `PostToolUse` error masking (`Traceback`/`psycopg2` → `{"status":"query_failed","error_code":"INVALID_FILTER"}` at `POSTTOOLUSE_SUPPLEMENT.md:3.4`) sanitizes raw failures before hub sees them, while `SubagentStop` rollback audit verifies compensation transaction executed — if missing → `decision: "block"` → subagent retries with correct semantics. Coordinator sees clean `error_code` to branch on — all without ad-hoc `try/except` scattered in agent code.

| Concept | Pointer |
|---|---|
| Unified deployment contract | `hooks.py:795-860` (`UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT`) + `UNIFIED_CONFIG_SUPPLEMENT.md:1` |
| Delegated authority ($500 → ServiceNow + PO gate) | `hooks.py:UNIFIED_HOOKS_CONFIG:PreToolUse:create_purchase_order + SubagentStop` + `UNIFIED_CONFIG_SUPPLEMENT.md:3.1` + `FDE_PERSPECTIVE.md:7.1` |
| GDPR/HIPAA sanitization + EU residency | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:query_employee_db + SubagentStart` + `PII_PATTERNS` + `UNIFIED_CONFIG_SUPPLEMENT.md:3.2` |
| SLA/CSAT (tier → block premature exit) | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart/SubagentStop` + `UNIFIED_CONFIG_SUPPLEMENT.md:3.3` |
| OTel APM (trace → flame graph) | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart + PostToolUse:Agent` + `UNIFIED_CONFIG_SUPPLEMENT.md:4.1` |
| Context + provenance | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:Agent + SubagentStop` + `UNIFIED_CONFIG_SUPPLEMENT.md:4.2` |
| Sandbox + regression + teardown | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart + SubagentStop` + `UNIFIED_CONFIG_SUPPLEMENT.md:4.3` |
| Error rollbacks (sanitized error_code + rollback gate) | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:execute_sql + SubagentStop` + `UNIFIED_CONFIG_SUPPLEMENT.md:5` |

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

## 8. Subagent Isolation, Hub-and-Spoke & Why Hook Injection Is Necessary

> **New supplements:** `Exercise-3/FDE_PERSPECTIVE.md` (FDE enterprise deployment: cost gating, HIPAA, OTel, RBAC, auto-conversion) + `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md` (§6.5 scoped RBAC) + `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md` (§6.6 decentralized declarative `Stop→SubagentStop`) extend §6.5-6.6. The isolation principles below explain *why* those injections are necessary.

> **Principle:** All subagents are **isolated by default** — stateless, no shared memory, no lateral communication — and that is precisely why hook injection is necessary. (`Exercise-3/POSTTOOLUSE_SUPPLEMENT.md:4`)

### 8.1 Aren't all subagents isolated? Contextually isolated? Hub-and-Spoke?

- **Isolated:** Yes. Subagents are stateless functions executing independent API calls with no shared memory, global variables, or inter-agent channels (`hooks.py:1-47` header; `Exercise-2/agents.py` scoped `AgentDefinition`).
- **Contextually isolated:** Yes. A subagent does not inherit coordinator chat history, system instructions, or prior subagent outputs unless explicitly passed in its prompt payload. Stripping metadata before synthesis causes attribution failures (`Exercise-2/models.py` `Finding` vs stripped claims).
- **Hub-and-Spoke:** Yes. All communication flows exclusively through the hub (coordinator) and never laterally between spokes. (`Exercise-3/agent.py:175-278` decomposition → `asyncio.gather` → unified `HandoffSummary`)

### 8.2 Why the technical value exists — the Redis/budget injection pattern

Because subagents have zero default access to outside context, they cannot natively know about runtime state (remaining token budgets) or external infrastructure (Redis cache holding pre-parsed documents).

```
                ┌──────────────────────────────────┐
                │   Coordinator / Execution Host   │
                └───────────────┬──────────────────┘
                                │
               (SubagentStart: injects Redis key
                & remaining token budget into context)
                                │
                                ▼
                   ┌─────────────────────────┐
                   │  Isolated Spoke Agent   │
                   │  (Knows ONLY its prompt │
                   │   + injected context)   │
                   └─────────────────────────┘
```

*The Problem:* If Subagent B needs data Subagent A cached in Redis, B cannot ask A directly (violates hub-and-spoke) nor guess the cache location (contextual isolation).
*The Solution via `SubagentStart`:* Hook injects cache pointer (`cache_key: "doc_summary_123"`) and execution params (`budget_remaining: 1200_tokens`) into `additionalContext` at spawn (`hooks.py:46-55` `return {"additionalContext": ...}`).
*The Result:* Subagent receives exact infrastructure pointer in isolated prompt — no agent-to-agent chatter, no leaky globals, no boundary violation. See `POSTTOOLUSE_SUPPLEMENT.md:4.2-4.4` for 6 injection patterns (tenant compliance, tier routing, cost-center audit, OTel, sandbox, budget/cache).

### 8.3 Token awareness & execution parameters for cached data

**Is the subagent aware of its remaining tokens? No.** (`POSTTOOLUSE_SUPPLEMENT.md:4.3`)
- No global/session scope — only immediate input array + `max_tokens`.
- Stateless API invocations — fresh isolated request each time (`Exercise-1/agent_loop.py:79-84`).
- Shared ceiling problem: 10,000-token enterprise ceiling with 8,800 consumed → uninformed subagent emits 2,000-word response breaching threshold. Injecting `budget_remaining: 1200_tokens` via `additionalContext` lets it adaptively condense.

**Why execution parameters are needed for "already collected data":** (`POSTTOOLUSE_SUPPLEMENT.md:4.4`)
- **Access pointers vs. context bloat:** `cache_key` allows retrieval via tool vs packing hundreds of thousands of tokens into prompt.
- **Dynamic chunk & scope partitioning:** `start_page:50, end_page:100, focus_fields:["financial_metrics"]` tells subagent which slice to process — avoids re-analyzing handled parts.
- **Output concurrency & format targets:** Params provide schema/depth/char limits so output matches downstream synthesis expectations.

---

## 9. Mandatory vs Optional Execution Parameters

Divided as in `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md:5`. All pointers below are authoritative file:line.

### 9.1 Subagent Configuration & Tool Calling (`AgentDefinition` / Tool Gate)

**Mandatory:**
- **`allowedTools` containing `"Task"` (or `"Agent"`)**: Binary gate for coordinator to spawn subagents. Without it, `query()` cannot invoke any subagent. (`Exercise-2/README.md:Step1` · `Exercise-2/agents.py` · `Exercise-3/gate.py:109-142`)
- **`AgentDefinition` triple** (every subagent strictly requires):
  1. **Description** — coordinator LLM uses it to decide when to invoke.
  2. **System Prompt** — behavioral instructions/persona.
  3. **Tool Restrictions** — scoped permissions (`tools=["WebSearch","WebFetch"]` vs `["Read","Grep","Glob"]` vs `[]`).
- **Assigned Subtopic / Task Objective (in Prompt)**: Must be injected dynamically — subagents start with zero inherited state.

**Optional / Context-Dependent:**
- **`context_instructions`**: Operational guidelines passed alongside subtopic.
- **Raw Collected Data (`raw_data`)**: Forwarded intermediate results — mandatory *only* when downstream depends on prior outputs (e.g., `Finding[]` → synthesis), else not required.
- **Structured Provenance Metadata (`source_url`, `title`, `page_number`)**: Optional for internal execution, mandatory when downstream synthesis requires attribution (see `Exercise-2/models.py` `verify_attribution()` + 8 errors when stripped).

### 9.2 Messages API Call Parameters (`client.messages.create`)

As implemented in `Exercise-1/agent_loop.py:79-84`:

**Mandatory:**
- **`model`** — model identifier (e.g., `MODEL_NAME` `claude-haiku-4-5-20251001`) — `agent_loop.py:80`.
- **`max_tokens`** — upper generation ceiling — `agent_loop.py:81`.
- **`messages`** — turn array with at least user role/content — `agent_loop.py:74,82`.

**Optional:**
- **`system`** — top-level persona/instruction string (API accepts without it, but standard).
- **`tool_choice`** — controls tool selection; defaults auto; `'any'` is anti-pattern (prevents `end_turn`).

### 9.3 Loop Control Parameters

**Mandatory for Primary Control:**
- **`stop_reason` Inspection** — only authoritative signal (`"tool_use"` → continue, `"end_turn"` → terminate) — `agent_loop.py:89-113`.

**Optional (Secondary Safeguard):**
- **`max_refinement_iterations` / Iteration Caps** — secondary safety net (`agent_loop.py:63` `MAX_ITERATIONS=20`). Must **never** be primary termination.

### 9.4 Summary Reference Table

| Execution Parameter | Level | Purpose / Role |
|---|---|---|
| **`allowedTools: ["Task" / "Agent"]`** | **Mandatory** | Binary capability gate allowing coordinator to spawn subagents |
| **`AgentDefinition` (Desc, System Prompt, Tools)** | **Mandatory** | Programmatic definition enabling dynamic selection and scoping |
| **`model`, `max_tokens`, `messages`** | **Mandatory** | Core API payload required to create a message turn |
| **`stop_reason` check** | **Mandatory** | Authoritative primary control logic for loop continuation/exit |
| **`system` (in API call)** | **Optional** | Role/persona behavioral constraints |
| **`context_instructions` / `raw_data`** | **Optional** | Injected only when subagent requires task-specific context or prior findings |
| **Structured Metadata (`source_url`, etc.)** | **Optional** | Required only if downstream synthesis mandates attribution |
| **Iteration Cap (`max_refinement_iterations`)** | **Optional** | Secondary fallback safeguard against runaway execution |

> For a missing-metadata attribution failure walkthrough, see `Exercise-2/TEST_LOGS.md:118-126` — 8 errors trace back to coordinator stripping `source_url`/`page_number` before synthesis, not synthesis prompt.

---

## 10. Decision Checklist (for the exam and for code review)

- [ ] Financial / security / compliance operation? → **must** have programmatic gate (`PreToolUse` / code-level `if not verified: block`). Prompt-only is wrong.
- [ ] `process_refund` (or equivalent) checks `session.is_verified()` and `customer_id` match via **both** `PreToolUse` hook and `gated_*` wrapper (defense in depth)?
- [ ] Bypass test exists proving 8% → 0% (model tries skip, gate blocks, recovery requires `get_customer`)?
- [ ] Handoff has all 5 fields validated by `is_complete()`, self-contained (human needs no transcript), no placeholders?
- [ ] Multi-concern: decompose → `asyncio.gather` / parallel `Task` with shared verified context → unified handoff mentioning each concern by specific ID/amount?
- [ ] Hooks wired correctly: `PreToolUse` for blocking (including `Agent` spawning), `PostToolUse(Agent)` with `updatedToolOutput` for transform, `SubagentStart` observational only, `SubagentStop` with `decision:block` for completion gating, subagent-scoped hooks where per-agent policy needed?

---

## 11. Task Decomposition Strategies — Fixed Pipelines vs Dynamic Adaptive + Attention Dilution

> **Exam focus:** Two patterns + selection rule + one failure mode. Companion deep dive: `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md`.
> **Rule:** Match pattern to task characteristics, not sophistication. Attention dilution is architectural — fix is multi-pass, not model/prompt/context-window.

### 11.1 Fixed Sequential Pipelines (Prompt Chaining)

**Definition:** Predetermined steps that execute **in order**. Output of Step N is input to Step N+1. Sequence does **not** change based on intermediate results.

```
User input → [Step 1: local analysis] → [Step 2: integration] → [Step 3: compile] → Output
              (predetermined)            (predetermined)         (predetermined)
```

**Example — Code review pipeline (`Exercise-3/agent.py:194-241`):**

1. For each file, run a local analysis pass (style, bugs, complexity).
2. After all local passes, run a cross-file integration pass (data flow, API consistency, import chains).
3. Compile results into a unified review report.

This is **fixed** because steps are known before execution — `Exercise-1/agent_loop.py:79-110` `TOOLS` + `stop_reason` loop and `Exercise-3/agent.py:194-201` `concerns = [return, billing_dispute, account_update]` + `asyncio.gather` + `handoff.py:64-81` `compile_handoff` follow the same predetermined sequence.

**Best for:** Predictable, structured tasks where steps are known in advance — code reviews, document processing, data extraction pipelines, compliance checks. `Exercise-4/hooks.py:118-175` PostToolUse normalisation (epoch/ISO/DD/MM/YYYY → ISO) is a fixed extraction pipeline.

**Advantages:** Consistent and reliable (same input → same path), easy to debug (know which step produced which output), easy to monitor (log each step).

**Limitations:** **Cannot adapt** to unexpected findings. If Step 2 discovers something that should change Step 3, the pipeline can't adjust — steps are fixed regardless of what turns up.

### 11.2 Dynamic Adaptive Decomposition

**Definition:** Agent starts with high-level goal, performs initial investigation, generates a plan based on findings. As it executes, discovery **changes remaining steps** — plan evolves.

```
Goal → [Investigate] → [Plan based on findings] → [Execute → discover → reprioritise] → [Adapt ...]
```

**Example — Adding tests to a legacy codebase:**

1. Map the codebase structure (directories, modules, dependencies).
2. Identify high-impact areas (most-used modules, most bugs, untested critical paths).
3. Create a prioritised test plan based on the mapping.
4. Start writing tests. Discover that Module A depends on Module B, which has no tests.
5. Reprioritise: test Module B first so Module A's tests can rely on it.
6. Continue adapting as new dependencies and issues emerge.

Step 5 wouldn't exist in a fixed pipeline — discovery forced it.

**Best for:** Open-ended investigation where full scope is **not known at start** — legacy system exploration, security audits, research projects, debugging unfamiliar codebases. `Exercise-2/coordinator.py:62-80` coordinator that builds plan after mapping findings → reprioritises; `Exercise-3/agent.py:72-136` adaptive recovery after gate block.

**Advantages:** Adapts to problem — discovers and responds to unexpected complexity; more thorough for open-ended tasks (doesn't force-fit predetermined plan).

**Limitations:** Less predictable — execution time varies with discovery; harder to estimate completion/resource usage; more difficult to debug.

### 11.3 Selecting the Right Pattern (Exam Framework)

| Task Characteristics | Pattern | Reasoning |
|----------------------|---------|-----------|
| Steps known in advance, structured input | **Fixed pipeline** | Consistency and reliability outweigh adaptability |
| Open-ended, unknown scope | **Dynamic decomposition** | Adaptability is essential when problem is not fully defined |
| Multi-file code review | **Fixed pipeline** | Per-file analysis + cross-file integration is predictable |
| Legacy codebase exploration | **Dynamic decomposition** | Dependencies and issues emerge during investigation |
| Document extraction | **Fixed pipeline** | Fields and format are predetermined |
| Debugging an unfamiliar system | **Dynamic decomposition** | Root cause is unknown; investigation must adapt |

> **Exam trap:** Presenting a fixed pipeline for an open-ended investigation (or dynamic for a structured extraction) — match to characteristics, not sophistication. If question names `code review / document processing / data extraction / compliance check` → fixed. If `legacy exploration / security audit / research / unfamiliar codebase` → dynamic.

### 11.4 The Attention Dilution Problem — Architectural Failure Mode

**Definition:** Specific failure mode when agent processes **too many items in a single pass** → **inconsistent depth** — thorough for some items, misses obvious issues in others. *Not a model capability problem.*

**Telltale symptoms:**

- Detailed feedback for first few files, increasingly shallow for later files.
- Pattern flagged as problematic in one file while identical code is approved in another (inconsistent evaluation).
- Obvious bugs missed in some files while minor style issues are caught in others.

**Why it happens:** Model allocates attention across all items in context. With too many items, attention per item decreases — early items get disproportionate attention, later items get skimmed. `WORKFLOW_ENFORCEMENT.md:8.3` shared ceiling + `POSTTOOLUSE_SUPPLEMENT.md:4.3` stateless isolation explain why budget doesn't auto-balance.

**The fix: Multi-pass architecture** (two layers):

1. **Per-item local analysis passes:** Analyse each file individually in its own pass — **full attention budget focused on a single item**.
2. **Cross-item integration pass:** After all local passes, run a **separate pass** across all items for cross-cutting concerns (data flow, inconsistent pattern usage, cross-file dependencies).

```
BAD  (single pass):  [File1..File14 in one prompt] → skim late files

GOOD (multi-pass):   [File1 alone] → dedicated pass  ┐
                     [File2 alone] → dedicated pass  │
                     ...                              ├─ local passes (consistent depth)
                     [File14 alone]→ dedicated pass  ┘
                     [Integration: cross-file data flow + pattern consistency]
```

- Per-item passes catch **local issues consistently** (each gets dedicated attention) — null pointer / SQLi in Files 10–14 would be caught.
- Integration pass catches **cross-item issues** (focus on relationships) — inconsistent `forEach` evaluation across files.

**Practical example: 14-file code review (`Exercise-3/agent.py:211-223` local-per-concern + `handoff.py:109-148` integration analogue):**

- *Single-pass results:* Files 1–5 detailed with line references, bug IDs, suggestions; Files 6–9 moderate; Files 10–14 superficial — **misses null pointer bugs and SQL injection vulnerabilities**; `forEach` flagged inefficient in File 3 while identical code in File 11 gets no comment.
- *Multi-pass results:* 14 per-file passes (each file gets dedicated pass) + cross-file integration pass → catches bugs in Files 10–14 **and** identifies inconsistent `forEach` (integration specifically checks cross-file pattern consistency).

The fix is **not** a better model, larger context window, or more detailed prompt — it is **structural**.

### 11.5 Exam Traps — Attention Dilution

| Distractor (Wrong) | Why It Fails | Correct |
|---------------------|-------------|---------|
| **Upgrade to larger context window** | Architectural, not size — more tokens still dilutes attention per item. See `WORKFLOW_ENFORCEMENT.md:8.3` shared ceiling. | Multi-pass |
| **Stronger system prompt emphasising equal thoroughness** | Better prompts improve average quality but don't solve allocation. | Multi-pass (structural) |
| **Single-pass with better prompts as equivalent to multi-pass** | Cannot guarantee dedicated attention per item regardless of prompt quality. | Multi-pass |
| **Batch into groups (e.g., 5 per batch) without integration pass** | Reduces dilution within batch but **misses cross-batch data flow / pattern consistency**. | Batching **plus** dedicated cross-file integration pass — `handoff.py:143-147` `concerns[]` + `agent.py:249-258` |
| Fixed pipeline for open-ended task / dynamic for structured task | Wrong adaptability trade-off — see §11.3 selection table. | Match to characteristics |

> **Memory rule:** If stem says "first few detailed, later shallow" or "same pattern flagged in File X, approved in File Y" → **attention dilution → multi-pass (per-item + integration)**. Not model, not context window, not prompt.

### 11.6 Practice Scenario — 14-File Review

**Question:** A code review agent processes 14 files and produces detailed feedback for the first 5 files but misses obvious bugs in files 10–14. It also flags a `forEach` loop as inefficient in one file while approving identical code in another. What is the root cause and the most appropriate solution?

| Option | Text | Verdict |
|--------|------|---------|
| **A** | Reduce the number of files per review to 5 and process in sequential batches of 5 files each | **Partial / Incomplete** — reduces dilution within batches but without cross-file integration pass, data flow + pattern inconsistencies across batches go undetected. Near-miss distractor. |
| **B** | The model context window is too small — upgrade to a model with a larger context window | **Wrong** — attention dilution is architectural, not context-size/model-capability. Larger window still dilutes when 14 files in one pass. |
| **C** | Add a stronger system prompt emphasising equal thoroughness | **Wrong** — better prompts improve average but don't solve fundamental allocation. |
| **D** | **Split the review into per-file local analysis passes plus a separate cross-file integration pass to avoid attention dilution** | **Correct** — each file gets dedicated attention (catches bugs in 10–14); integration pass catches inconsistent `forEach` and cross-file data flow. Structural fix. |

**Answer: D** — `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:7` full breakdown: **A** is the batched near-miss that misses cross-file consistency; **B/C** are classic `gate.py:171-184` prompt/model probabilistic-vs-structural traps.

For concept checks and SDK wiring (`AgentDefinition` per file + integration `AgentRequest`), see `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:8-9` (`Exercise-2/coordinator.py:189-224` `asyncio.gather` + `Exercise-3/agent.py:211-223`).

### 11.7 Pointers

| Concept | Pointer |
|---------|---------|
| Fixed pipeline (prompt chaining) | `Exercise-1/agent_loop.py:77-110` · `Exercise-3/agent.py:194-241` + `handoff.py:64-81` |
| Dynamic adaptive | `Exercise-2/coordinator.py:62-80` · `Exercise-3/agent.py:72-136` adaptive recovery |
| Selection framework | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:4` + this §11.3 table |
| Attention dilution + multi-pass fix | `Exercise-2/coordinator.py:189-224` · `Exercise-3/agent.py:211-223` + `handoff.py:109-148` |
| 14-file example + exam traps | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:5-7` |
| Practice scenario (D correct, A partial) | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:7` + this §11.6 |
| Supplement deep dive | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md` (canonical, now §11 verbatim line-by-line) |

---

## 12. Decision Checklist (for the exam and for code review) — extended with Task Decomposition (§11)

**Workflow enforcement (§2–§9):**

- [ ] Financial / security / compliance operation? → **must** have programmatic gate (`PreToolUse` / code-level `if not verified: block`). Prompt-only is wrong.
- [ ] `process_refund` (or equivalent) checks `session.is_verified()` and `customer_id` match via **both** `PreToolUse` hook and `gated_*` wrapper (defense in depth)?
- [ ] Bypass test exists proving 8% → 0% (model tries skip, gate blocks, recovery requires `get_customer`)?
- [ ] Handoff has all 5 fields validated by `is_complete()`, self-contained (human needs no transcript), no placeholders?
- [ ] Multi-concern: decompose → `asyncio.gather` / parallel `Task` with shared verified context → unified handoff mentioning each concern by specific ID/amount?
- [ ] Hooks wired correctly: `PreToolUse` for blocking (including `Agent` spawning), `PostToolUse(Agent)` with `updatedToolOutput` for transform, `SubagentStart` observational only, `SubagentStop` with `decision:block` for completion gating, subagent-scoped hooks where per-agent policy needed?

**Task decomposition (§11):**

- [ ] Pattern matched to task? Code review / document extraction / compliance check → fixed sequential pipeline; legacy exploration / security audit / unfamiliar debugging → dynamic adaptive.
- [ ] Multi-item review (e.g., 14 files) uses **multi-pass architecture**? Per-file local analysis passes (dedicated attention) + separate cross-file integration pass (data flow + pattern consistency).
- [ ] Attention dilution traps rejected? Not model upgrade, not larger context window, not stronger prompt, not batching without integration — `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:6`.
- [ ] Practice scenario recognized? Detailed early + shallow late + inconsistent pattern flag → **D: per-file + integration**, A is partial (batching without integration misses cross-file) — §11.6.

---

## Appendix — File Index

*   `Exercise-3/tools.py` — 3 tool JSON Schemas + mock DB + `_process_refund_impl`
*   `Exercise-3/gate.py` — `SessionState`, `gated_get_customer`, `gated_process_refund`, `pre_tool_use_gate_hook`, `SDK_HOOKS_EXAMPLE`, `ENFORCEMENT_SPECTRUM`
*   `Exercise-3/handoff.py` — `HandoffSummary` (5 fields + `is_complete()`), `compile_handoff`, single + multi-concern examples
*   `Exercise-3/hooks.py` — `handle_subagent_start/stop`, `handle_pre/post_tool_use`, subagent-scoped hooks (`SCOPED_*_HANDLERS` + 6 personas), `UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT` (production contract), `Stop→SubagentStop` auto-conversion (`AUTO_CONVERSION_DOC` + `FDE_DECLARATIVE_FRONTMATTERS` 6+chained) — 6-pattern PostToolUse + 6-gate SubagentStop + 6 scoped + 6 auto + unified 6-use-case contract
*   `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md` — 6 PostToolUse patterns (3 detailed + 3 enterprise), isolation & hub-and-spoke, mandatory vs optional parameter tables — supplement to §6.2/§8/§9
*   `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md` — 6 SubagentStop completion-gate patterns (3 business: SEC disclosure/MSA/ticket + 3 technical: JSON schema/provenance/pytest) with lifecycle diagram and hook-vs-hook table — supplement to §6.4
*   `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md` — 6 subagent-scoped least-privilege patterns (3 business: $500 procurement vs support / NDA redlining / HR vs directory PII + 3 technical: SQL read-only vs migration / log compression vs fast search / sandbox token injection) + RBAC matrix — supplement to §6.5
*   `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md` — 6 FDE declarative `Stop→SubagentStop` auto-conversion patterns (3 business: SAP/Coupa $10k / legal redline / CRM audit + 3 technical: pytest/ruff / sandbox teardown / schema provenance) + chained YAML + decentralization principle — supplement to §6.6
*   `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md` — **NEW** — Unified `ClaudeCodeOptions(hooks={...})` production deployment contract: 6 holistic use cases (3 business: ERP $500 spend + PO gate / GDPR/HIPAA sanitization + EU residency / SLA-CSAT + 3 technical: OTel APM / context+provenance / sandbox+regression+teardown) + error rollbacks — supplement to §6.7
*   `Exercise-3/FDE_PERSPECTIVE.md` — Forward Deployed Engineer deployment view: 7 hook categories as enterprise integration points (PreToolUse cost gating, PostToolUse HIPAA/context, SubagentStart OTel/tenant, SubagentStop QA, scoped RBAC, Stop→SubagentStop auto-conversion §6, **unified config contract §7**) with end-to-end patterns and pointers
*   `Exercise-3/agent.py` — `dispatch_tool`, 3 mocked tests + live Messages API loop
*   `Exercise-3/handoff_output.json` — generated unified handoff artifact
*   `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md` — **NEW** — Task decomposition: fixed sequential pipelines (prompt chaining) vs dynamic adaptive + attention dilution multi-pass fix (per-file + cross-file integration) + 14-file example + 4 exam traps + practice scenario (D correct, A partial) + §11 verbatim line-by-line breakdown — supplement to §11 — companion deep dive
*   `Exercise-5/pipeline.py` — **NEW** — 6-step multi-pass code review pipeline: `load_codebase` (14 files, 10+ threshold) + `single_pass_review` (diluted baseline) + `per_file_review` (structured `FileReview` + consistent `bugCount`) + `cross_file_pass` (data flow, API consistency, pattern) + `compare_results` (std dev + drop-off) + `find_contradictions` (forEach File_03 vs File_11) + live loop — see `Exercise-5/README.md`
*   `Exercise-5/sample_codebase/` — 14 .ts files (`File_01.ts`–`File_14.ts`, 17–34 lines) with mixed good/bugs + repeated patterns: `forEach` in `File_03`/`File_11`/`File_14`, SQL injection in `File_04/10/11/12/13/14`, null pointers in `File_01/03/06/10/11/12/13/14`, import chains for cross-file data flow
*   `Exercise-5/comparison_output.json` — generated artifact after `python pipeline.py` (single + per-file + cross-file + stats + contradictions)
*   `CODE_MAPPING_POINTER.md` — quick-lookup table from concept to exact file:line (this document's companion — now §6b/6d/6e/6f/6g/6h/6i + §11 task decomposition + Exercise-5 expanded)

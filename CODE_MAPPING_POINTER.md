# Code Mapping Pointer — Workflow Enforcement & Handoff

> One-page lookup from exam concept → exact file:line in `Exercise-3/`. Open alongside `WORKFLOW_ENFORCEMENT.md`.

## How to use
`file:line` below is the authoritative implementation. Open in editor (e.g., `code Exercise-3/gate.py:65`) or `Cmd+Click` in VS Code.

---

## 1) Why programmatic, not prompt — Enforcement spectrum

| Concept | Pointer | Note |
|---|---|---|
| Enforcement spectrum docstring | `Exercise-3/gate.py:171-184` | `ENFORCEMENT_SPECTRUM` — 92% vs 100% rule |
| Exam decision rule comment | `Exercise-3/gate.py:12` + `Exercise-3/README.md:52-59` | "ONLY correct answer for financial/security/compliance" |
| Tool dependency that needs enforcement | `Exercise-3/tools.py:62-109` | `TOOLS` — `get_customer → process_refund` |
| System prompt vs gate wiring (live loop) | `Exercise-3/agent.py:335-336` | prompt says "Always verify", code comment "gate enforces deterministically" |

---

## 2) Prerequisite gate — Physically blocking execution

| Concept | Pointer | Note |
|---|---|---|
| Session state tracker | `Exercise-3/gate.py:27-46` | `SessionState` — `verified`, `verified_customer_id`, `is_verified():45-46` |
| Global session singleton | `Exercise-3/gate.py:50` | `session = SessionState()` |
| Wrapper that updates verification | `Exercise-3/gate.py:56-62` | `gated_get_customer` — marks verified only if DB returns `verified=True` |
| **Primary gate** — blocks if unverified | `Exercise-3/gate.py:65-95` | `gated_process_refund` — `if not session.is_verified(): return BLOCKED_BY_PREREQUISITE_GATE:78-84` |
| Customer-ID match check | `Exercise-3/gate.py:87-91` | `if customer_id != session.verified_customer_id: CUSTOMER_MISMATCH` |
| Gate pass → real refund | `Exercise-3/gate.py:93-95` | `return _process_refund_impl(...)` |
| **SDK hook** — same gate as PreToolUse | `Exercise-3/gate.py:145-165` | `pre_tool_use_gate_hook` — `decision:block` / `decision:allow` |
| Hook config (SDK wiring) | `Exercise-3/gate.py:109-142` | `SDK_HOOKS_EXAMPLE` — `hooks.PreToolUse[matcher:process_refund]` |
| Real impl that gate protects | `Exercise-3/tools.py:48-57` | `_process_refund_impl` — only called after gate passes |
| Dispatcher — hook fires before dispatch | `Exercise-3/agent.py:37-66` | `dispatch_tool:40-46` — `handle_pre_tool_use` → `BLOCKED_BY_HOOK` |
| Mock DB (verified vs unverified) | `Exercise-3/tools.py:13-19` | `CUSTOMERS` — `unverified@example.com: verified=False` |

**Data flow (read top→bottom):**

```
tools.py:93   process_refund schema declares "Requires prior … get_customer"
gate.py:27    SessionState defines ground truth
gate.py:56    gated_get_customer sets ground truth
gate.py:65    gated_process_refund checks ground truth before _process_refund_impl
gate.py:145   pre_tool_use_gate_hook = same check as SDK hook (decision:block)
agent.py:40   dispatch_tool simulates hook — blocks before gated_process_refund
tools.py:48   _process_refund_impl — unreachable when blocked
```

---

## 3) 8% vs 0% — Prompt failure vs gate success

| Concept | Pointer | Note |
|---|---|---|
| Probabilistic prompt header | `Exercise-3/gate.py:4` + `Exercise-3/agent.py:86` | "Always verify … (92% effective — probabilistic)" |
| Deterministic gate header | `Exercise-3/gate.py:5-6,65-68` | "Deterministic: 0% failure — physically blocks" |
| **Bypass test** — proves 8%→0% | `Exercise-3/agent.py:72-136` | `test_gate_blocks_bypass` — model skips, gate blocks, recovery succeeds |
| Simulated 8% bypass attempt | `Exercise-3/agent.py:91-95` | `dispatch_tool("process_refund", …)` without prior `get_customer` |
| Block detection | `Exercise-3/agent.py:99-107` | checks `BLOCKED_BY_PREREQUISITE_GATE` / `BLOCKED_BY_HOOK` / `not verified` |
| Forced recovery path | `Exercise-3/agent.py:118-133` | `get_customer → is_verified()==True:123` → retry refund → `status:refunded:130` |
| Live-loop bypass (real model) | `Exercise-3/agent.py:315-371` | `run_live_loop:340-363` — Messages API with gate-enforced dispatch |
| Spectrum table (exam-facing) | `Exercise-3/README.md:52-59` + `Exercise-3/gate.py:171-184` | Distractors vs correct answer |

---

## 4) Structured handoff — 5 required fields

| Concept | Pointer | Note |
|---|---|---|
| Handoff constraint (no transcript) | `Exercise-3/handoff.py:1-16` | "Human has NO access … ONLY handoff" |
| **Schema** — 5 fields + concerns | `Exercise-3/handoff.py:25-34` | `HandoffSummary` dataclass |
| Validation — is_complete() | `Exercise-3/handoff.py:36-55` | checks `len≥20`, placeholders, `refund_amount≥0` |
| Serialization | `Exercise-3/handoff.py:57-61` | `to_json()` / `to_dict()` |
| Factory | `Exercise-3/handoff.py:64-81` | `compile_handoff` — requires all 5 |
| Single-concern example | `Exercise-3/handoff.py:87-106` | `example_single_concern_handoff` — ORD-5001 $199.99 |
| Multi-concern example | `Exercise-3/handoff.py:109-148` | `example_multi_concern_handoff` — 3 concerns, $498.99 exposure |
| Handoff test (single) | `Exercise-3/agent.py:139-172` | `test_handoff_single_concern:145-157 is_complete()` |
| SubagentStop validates handoff | `Exercise-3/hooks.py:58-79` + `Exercise-3/agent.py:167-172,273` | `handle_subagent_stop` blocks if `customer_id`/`recommended_action` missing |
| Generated artifact | `Exercise-3/handoff_output.json:1` | written by `agent.py:305-307` |

**Field → validation line:**

```
customer_id          handoff.py:39  not empty / not TBD/N/A/placeholder
conversation_summary handoff.py:41  len≥20 + no todo/placeholder/tbd
root_cause_analysis  handoff.py:43  len≥20 + same placeholder check
refund_amount        handoff.py:45-46  ≥0; null allowed if N/A
recommended_action   handoff.py:48  len≥20 + placeholder check
concerns[]           handoff.py:33,143  [{"concern","status","detail"}] ×3
```

---

## 5) Multi-concern — Decompose + parallel investigate + unified handoff

| Concept | Pointer | Note |
|---|---|---|
| User message with 3 concerns | `Exercise-3/agent.py:184-190` | "return ORD-5001 + dispute ORD-5003 + address 123 New St" |
| Decomposition list | `Exercise-3/agent.py:194-201` | `concerns = [return, billing_dispute, account_update]` |
| Subagent lifecycle (parallel) | `Exercise-3/agent.py:205-206` | `handle_subagent_start(sub_multi_1/sub_multi_2)` |
| **Parallel gather** — shared verified context | `Exercise-3/agent.py:211-223` | `async_dispatch + asyncio.gather(get_customer, lookup_order ORD-5001, lookup_order ORD-5003)` |
| Timing (max vs sum) | `Exercise-3/agent.py:224` | `0.15s parallel vs 0.45s sequential — latency = max` |
| Gate check for refund concern (1) | `Exercise-3/agent.py:232-234` | `dispatch_tool(process_refund, CUST-1001, 199.99)` — passes because verified |
| Handoff compilation (all 3) | `Exercise-3/agent.py:239-241` | `example_multi_concern_handoff()` |
| Exam checks — all 3 present | `Exercise-3/agent.py:249-258` | `ORD-5001 + ORD-5003 + 123 New St + CUST-1001 + $199.99 + concerns==3` |
| Handoff concerns breakdown | `Exercise-3/handoff.py:143-147` | `concerns[3]` — return / dispute / address |
| Failure message if omitted | `Exercise-3/agent.py:267` | "Handoff omitted at least one concern — poor experience" |
| Full test entry point | `Exercise-3/agent.py:175-278` | `test_multi_concern_parallel` |

---

## 6) SDK Hooks — Deterministic programmatic control

> SDK hooks provide deterministic, programmatic control over agent actions, subagent lifecycles, and tool execution.

| Hook | Pointer | Role & exam trap |
|---|---|---|
| PreToolUse (refund gate + spawning gate) | `Exercise-3/hooks.py:82-108` + `Exercise-3/gate.py:145-165` | **Can deny/rewrite** before run; only hook that can block `Agent/Task` spawning:95-101 |
| PostToolUse (transform coordinator view) | `Exercise-3/hooks.py:111-126` | **Can replace** `tool_output` via `updatedToolOutput`; for `Agent` tool, reshapes subagent result |
| SubagentStart (observational) | `Exercise-3/hooks.py:46-55` | **Cannot block spawning** — only log/inject `additionalContext`; trap: to enforce, use PreToolUse on Agent tool |
| SubagentStop (gate completion) | `Exercise-3/hooks.py:58-79` | **Can block completion** — `decision:block + reason` sends subagent back; does NOT transform output |
| Subagent-scoped Pre/PostToolUse | `Exercise-3/hooks.py:138-164` | `SUBAGENT_HOOKS_EXAMPLE` — billing cap $500:145-157 vs support agent: no cap |
| Stop → SubagentStop auto-conversion | `Exercise-3/hooks.py:166-193` | `AUTO_CONVERSION_DOC` — `Stop` in subagent frontmatter auto-fires as `SubagentStop` |
| Unified config | `Exercise-3/hooks.py:199-211` | `UNIFIED_HOOKS_CONFIG` — canonical `ClaudeCodeOptions(hooks=…)` shape |
| SDK hooks example | `Exercise-3/gate.py:109-142` | `SDK_HOOKS_EXAMPLE` |
| SubagentStop hook simulation (handoff) | `Exercise-3/agent.py:273-277` | validates unified handoff before allow |

### 6a) Pattern 1 — Financial Guardrails & Spawning Gates (PreToolUse)

| Concept | Pointer | Note |
|---|---|---|
| Refund limits $500+ | `Exercise-3/hooks.py:138-164` + `WORKFLOW_ENFORCEMENT.md:6.1` | `billing_cap.py` — `if amount>500 → block → supervisor` |
| Spawning protection | `Exercise-3/hooks.py:92-101` | `Agent/Task` matcher — block unauthorized delegation |
| Exam gate vs amount gate | `Exercise-3/gate.py:65-95` vs `WORKFLOW_ENFORCEMENT.md:6.1` | Same `PreToolUse` mechanism, different predicate |

### 6b) Pattern 2 — Data Scrubbing & Output Reshaping (PostToolUse) — `updatedToolOutput` before history

> `PostToolUse` intercepts and mutates tool results before coordinator via `updatedToolOutput`; on `Agent`/`Task` it reshapes subagent payload into history.

| Concept | Pointer | Note |
|---|---|---|
| **Core definition** | `Exercise-3/hooks.py:150-174` + `WORKFLOW_ENFORCEMENT.md:6.2` | Intercepts + mutates via `updatedToolOutput` before history append; only hook that transforms coordinator view |
| Metadata & Citation Structuring | `Exercise-3/hooks.py:168-172` + `Exercise-2/models.py` + `WORKFLOW_ENFORCEMENT.md:6.2` | Enforces `source_url`/`page_number`/`timestamps` — prevents hallucinated claims (8 errors when stripped: `Exercise-2/TEST_LOGS.md:118-126`) |
| Context Window Optimization | `Exercise-3/hooks.py:111-126` + `WORKFLOW_ENFORCEMENT.md:6.2` | Truncate/summarize verbose payloads — avoids `model_context_window_exceeded` |
| PII/HIPAA scrubbing | `Exercise-3/hooks.py:150-174` (PII_PATTERNS) + `WORKFLOW_ENFORCEMENT.md:6.2` | Regex `→ [REDACTED_*]` for SSN/card/secret — GDPR/HIPAA deterministic |
| Schema Normalization | `Exercise-3/hooks.py:150-174` + `Exercise-3/handoff.py:25-34` | Unstructured `dict` → strict `HandoffSummary`/`Finding` JSON |
| Telemetry & Error Extraction | `Exercise-3/hooks.py:150-174` + `WORKFLOW_ENFORCEMENT.md:6.2` | Inject latency/metrics/clean `error_code` without prompt change |
| Use case 1 — Research metadata | `WORKFLOW_ENFORCEMENT.md:6.2` (Problem→Hook→Outcome) | Wraps `findings`+`citation metadata` into envelope via `updatedToolOutput` |
| Use case 2 — Context pruning | `WORKFLOW_ENFORCEMENT.md:6.2` | Multi-MB PDF 50k→1.5k tokens — extract highlights, discard boilerplate |
| Use case 3 — PII redaction | `WORKFLOW_ENFORCEMENT.md:6.2` + `Exercise-3/hooks.py:150-174` | Enterprise PostgreSQL — deterministic regex sanitizer before history |
| Minimal metadata-enforcing impl | `WORKFLOW_ENFORCEMENT.md:6.2` (code block) | `if Agent/Task: findings.setdefault(source_url) → updatedToolOutput` |
| Coordinator view reshaping | `Exercise-3/hooks.py:119-123` + `Exercise-3/handoff.py:25-34` | Raw → structured `HandoffSummary` / `Finding` |

### 6c) Pattern 3 — SubagentStart: Strictly Observational, Context Injection & Telemetry

> Cannot block spawning (needs PreToolUse on Agent/Task); CAN log telemetry + inject `additionalContext`.

| Concept | Pointer | Note |
|---|---|---|
| **Business 1 — Tenant Compliance** | `Exercise-3/hooks.py:69-78` + `WORKFLOW_ENFORCEMENT.md:6.3` | `organization_id` → `additionalContext` GDPR Art.28 disclaimer |
| **Business 2 — Tier Routing** | `Exercise-3/hooks.py:69-78` + `gate.py:27-46` + `WORKFLOW_ENFORCEMENT.md:6.3` | `customer tier` → SLA/entitlement/warranty injection |
| **Business 3 — Cost-Center Audit** | `Exercise-3/hooks.py:69-78` + `Exercise-3/agent.py:93,205-206` | Log `workflow+persona+dept+timestamp` → Datadog/Snowflake chargeback |
| **Technical 1 — OTel Tracing** | `Exercise-3/hooks.py:69-78` + `WORKFLOW_ENFORCEMENT.md:6.3` | Child `trace_id`/`span_id` → `traceparent` via `additionalContext` |
| **Technical 2 — Ephemeral Sandbox** | `Exercise-3/hooks.py:69-78` + `WORKFLOW_ENFORCEMENT.md:6.3` | Provision Docker/scratch DB → `endpoint+token` in `additionalContext` |
| **Technical 3 — Budget/Cache** | `Exercise-3/hooks.py:69-78` + `WORKFLOW_ENFORCEMENT.md:6.3` | `token_budget` + `Redis cache_key` from state store → `additionalContext` |
| Trap — block requires PreToolUse | `Exercise-3/hooks.py:92-101` + `gate.py:109-142` | Never rely on `SubagentStart` to block; use `PreToolUse` on `Agent`/`Task` |

### 6d) Pattern 4 — Quality Assurance & Handoff Validation (SubagentStop)

| Concept | Pointer | Note |
|---|---|---|
| Deterministic validation | `Exercise-3/hooks.py:58-79` + `Exercise-3/handoff.py:36-55` | `is_complete()` — 5 fields, `decision:block` if missing |
| Automatic refinement | `Exercise-3/hooks.py:75` + `WORKFLOW_ENFORCEMENT.md:6.3` | `reason` sends subagent back to fix gaps |

---

## 7) Test runner — Run and verify

| Command | Pointer | Expected |
|---|---|---|
| Mocked demo (no key) | `Exercise-3/agent.py:281-310` — `run_demo()` | `python agent.py` → 3 PASS at `agent.py:293-300` |
| Live Messages API loop | `Exercise-3/agent.py:315-371` — `run_live_loop()` | `python agent.py --live` → gate blocks bypass with real model |
| Dispatch + hook simulation | `Exercise-3/agent.py:37-66` | `dispatch_tool` — hook → gated handler → PostToolUse |

---

## Quick open

```bash
# Open both docs side-by-side (VS Code)
code WORKFLOW_ENFORCEMENT.md CODE_MAPPING_POINTER.md

# Jump to any pointer
code Exercise-3/gate.py:65        # prerequisite gate
code Exercise-3/handoff.py:25     # HandoffSummary schema
code Exercise-3/hooks.py:58       # SubagentStop handler
code Exercise-3/agent.py:72       # bypass test
code Exercise-3/agent.py:175      # multi-concern parallel
```

## Artifact graph

```
WORKFLOW_ENFORCEMENT.md          ← narrative + code excerpts (this doc's companion)
CODE_MAPPING_POINTER.md           ← this file — table lookup
Exercise-3/tools.py               ← TOOLS + mock DB + _process_refund_impl
Exercise-3/gate.py                ← SessionState + gates + SDK_HOOKS_EXAMPLE
Exercise-3/handoff.py             ← HandoffSummary (5 fields) + examples
Exercise-3/hooks.py               ← all hook handlers + UNIFIED_HOOKS_CONFIG
Exercise-3/agent.py               ← dispatch + 3 tests + live loop
Exercise-3/handoff_output.json    ← generated unified handoff
```

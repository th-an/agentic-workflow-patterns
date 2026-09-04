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

> `PostToolUse` intercepts and mutates tool results before coordinator via `updatedToolOutput`; on `Agent`/`Task` it reshapes subagent payload into history. See `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md:1-3` for 6 detailed patterns.

| Concept | Pointer | Note |
|---|---|---|
| **Core definition** | `Exercise-3/hooks.py:181-306` + `WORKFLOW_ENFORCEMENT.md:6.2` + `POSTTOOLUSE_SUPPLEMENT.md:1` | Intercepts + mutates via `updatedToolOutput` before history append; only hook that transforms coordinator view |
| Metadata & Citation Structuring | `Exercise-3/hooks.py:181-306` (findings loop) + `Exercise-2/models.py` + `WORKFLOW_ENFORCEMENT.md:6.2` + `POSTTOOLUSE_SUPPLEMENT.md:3.1` | Enforces `source_url`/`page_number`/`timestamps` — prevents hallucinated claims (8 errors when stripped: `Exercise-2/TEST_LOGS.md:118-126`) |
| Context Window Optimization | `Exercise-3/hooks.py:181-306` (len>8000 pruning) + `WORKFLOW_ENFORCEMENT.md:6.2` + `POSTTOOLUSE_SUPPLEMENT.md:3.2` | Truncate/summarize verbose payloads — avoids `model_context_window_exceeded` (50k→1.5k) |
| PII/HIPAA scrubbing | `Exercise-3/hooks.py:PII_PATTERNS` + `WORKFLOW_ENFORCEMENT.md:6.2` + `POSTTOOLUSE_SUPPLEMENT.md:3.3` | Regex `→ [REDACTED_*]` for SSN/card/secret/phone — GDPR/HIPAA deterministic |
| Schema Normalization | `Exercise-3/hooks.py:181-306` (hetero normalization) + `Exercise-3/handoff.py:25-34` + `POSTTOOLUSE_SUPPLEMENT.md:3.6` | Unstructured `dict`/CSV/markdown → strict `HandoffSummary`/`Finding` JSON |
| Telemetry & Error Extraction | `Exercise-3/hooks.py:181-306` (ERROR_SIGNATURES + _telemetry) + `WORKFLOW_ENFORCEMENT.md:6.2` + `POSTTOOLUSE_SUPPLEMENT.md:3.4-3.5` | Inject latency/metrics/clean `error_code` without prompt change |
| Use case 1 — Research metadata | `WORKFLOW_ENFORCEMENT.md:6.2` + `POSTTOOLUSE_SUPPLEMENT.md:3.1` (Problem→Hook→Outcome) | Wraps `findings`+`citation metadata` into envelope via `updatedToolOutput` |
| Use case 2 — Context pruning | `WORKFLOW_ENFORCEMENT.md:6.2` + `POSTTOOLUSE_SUPPLEMENT.md:3.2` | Multi-MB PDF 50k→1.5k tokens — extract highlights, discard boilerplate |
| Use case 3 — PII redaction | `WORKFLOW_ENFORCEMENT.md:6.2` + `Exercise-3/hooks.py:PII_PATTERNS` + `POSTTOOLUSE_SUPPLEMENT.md:3.3` | Enterprise PostgreSQL — deterministic regex sanitizer before history |
| **Use case 4 — DB/API Error Masking** | `WORKFLOW_ENFORCEMENT.md:6.2` (additional) + `POSTTOOLUSE_SUPPLEMENT.md:3.4` + `hooks.py:ERROR_SIGNATURES` | `Traceback/psycopg2` → `{"status":"query_failed","error_code":"INVALID_FILTER"}` prevents security leakage |
| **Use case 5 — Cost & Telemetry Aggregation** | `WORKFLOW_ENFORCEMENT.md:6.2` (additional) + `POSTTOOLUSE_SUPPLEMENT.md:3.5` + `hooks.py:_telemetry` | Token/latency/model → Datadog/Prometheus + footer in `updatedToolOutput` |
| **Use case 6 — Heterogeneous Normalization** | `WORKFLOW_ENFORCEMENT.md:6.2` (additional) + `POSTTOOLUSE_SUPPLEMENT.md:3.6` + `hooks.py` hetero branch | CSV/markdown/JSON → uniform `{"content","metadata":{"agent_name","timestamp","subtopic"}}` |
| Minimal metadata-enforcing impl | `WORKFLOW_ENFORCEMENT.md:6.2` (code block) + `POSTTOOLUSE_SUPPLEMENT.md:6` | `if Agent/Task: findings.setdefault(source_url) → updatedToolOutput` |
| Coordinator view reshaping | `Exercise-3/hooks.py:181-306` + `Exercise-3/handoff.py:25-34` | Raw → structured `HandoffSummary` / `Finding` |
| **Supplement document** | `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md` | 6 patterns + isolation + mandatory/optional params — full reference |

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

### 6d) Pattern 4 — Quality Assurance & Completion Gates (SubagentStop) — `decision:block+reason`, does NOT mutate output

> `SubagentStop` is a completion gate — `decision:block + reason` forces loop re-entry; does **not** return `updatedToolOutput` (that is `PostToolUse`). See `SUBAGENTSTOP_SUPPLEMENT.md:1-4` + `WORKFLOW_ENFORCEMENT.md:6.4`.

| Concept | Pointer | Note |
|---|---|---|
| **Core definition** (gate, not transform) | `Exercise-3/hooks.py:120-260` + `WORKFLOW_ENFORCEMENT.md:6.4` + `SUBAGENTSTOP_SUPPLEMENT.md:1` | `end_turn` → gate → `allow` or `block+reason` → re-enter loop; `hooks.py:120` docstring |
| Deterministic validation (handoff) | `Exercise-3/hooks.py:120-260` (handoff branch) + `Exercise-3/handoff.py:36-55` `is_complete()` | 5 fields + placeholder/len≥20/≥0; `agent.py:167-172,273` tests blocking |
| Automatic refinement | `Exercise-3/hooks.py:120-260` `reason` injection | Sends subagent back with exact gap (e.g., missing disclosure/clause/key) |
| **Business 1 — Financial Disclosure** | `hooks.py:120-260` (APR/SEC Rule 206) + `WORKFLOW_ENFORCEMENT.md:6.4` + `SUBAGENTSTOP_SUPPLEMENT.md:3.1` | `Missing mandatory SEC Rule 206 disclosure` → block, no regulatory exposure |
| **Business 2 — Contract/MSA Completeness** | `hooks.py:120-260` (REQUIRED_CLAUSES) + `WORKFLOW_ENFORCEMENT.md:6.4` + `SUBAGENTSTOP_SUPPLEMENT.md:3.2` | `Missing indemnification clause assessment; review section 12` |
| **Business 3 — Ticket Resolution** | `hooks.py:120-260` (concerns status) + `WORKFLOW_ENFORCEMENT.md:6.4` + `SUBAGENTSTOP_SUPPLEMENT.md:3.3` | `Customer had 2 inquiries; you missed password reset` → prevents premature closure, CSAT |
| **Technical 1 — JSON Schema / Key Casing** | `hooks.py:120-260` (userId vs user_id) + `WORKFLOW_ENFORCEMENT.md:6.4` + `SUBAGENTSTOP_SUPPLEMENT.md:4.1` | Pydantic/jsonschema; `user_id`→`userId` + missing non-nullable → block with traceback |
| **Technical 2 — Provenance Enforcement** | `hooks.py:120-260` (findings source_url/page_number) + `WORKFLOW_ENFORCEMENT.md:6.4` + `SUBAGENTSTOP_SUPPLEMENT.md:4.2` + `Exercise-2/models.py` | Blocks if `source_url`/`document_name`/`page_number` missing; mirrors `TEST_LOGS.md:118-126` 8 errors |
| **Technical 3 — Test Suite Gate** | `hooks.py:120-260` (pytest/coverage) + `WORKFLOW_ENFORCEMENT.md:6.4` + `SUBAGENTSTOP_SUPPLEMENT.md:4.3` | `pytest -q` / `coverage --fail-under=80` → `Tests failed` + stderr trace → debug loop |
| Hook vs hook decision table | `SUBAGENTSTOP_SUPPLEMENT.md:5` + `WORKFLOW_ENFORCEMENT.md:6` | SubagentStop (block) vs PostToolUse (transform) vs PreToolUse (spawn gate) vs SubagentStart (observe) |
| **Supplement document** | `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md` | 6 patterns + lifecycle + end-to-end handoff flow — full reference |
| Handoff vs generic gate | `hooks.py:120-260` handoff branch (`is_complete`) vs 6 pattern branches | Same hook, different predicate — all use `decision:block` |

### 6e) Supplemental — Subagent Isolation, Hub-and-Spoke & Mandatory/Optional Parameters

> All subagents isolated by default — why hook injection via `additionalContext` is necessary. (`WORKFLOW_ENFORCEMENT.md:8` + `POSTTOOLUSE_SUPPLEMENT.md:4-5`)

| Concept | Pointer | Note |
|---|---|---|
| **Isolation principles** (3 Q&A) | `WORKFLOW_ENFORCEMENT.md:8.1` + `POSTTOOLUSE_SUPPLEMENT.md:4.1` | Isolated / contextually isolated / hub-and-spoke — zero shared memory, coordinator-only flow |
| **Hub-and-spoke diagram** | `WORKFLOW_ENFORCEMENT.md:8.2` + `POSTTOOLUSE_SUPPLEMENT.md:4.2` | Coordinator → `SubagentStart: Redis key + budget` → isolated spoke |
| **Why hook injection needed** | `WORKFLOW_ENFORCEMENT.md:8.2` + `hooks.py:46-55` | Redis `cache_key` + `budget_remaining` via `additionalContext` — no lateral chatter |
| **Token awareness (not aware)** | `WORKFLOW_ENFORCEMENT.md:8.3` + `POSTTOOLUSE_SUPPLEMENT.md:4.3` | No global scope, stateless, shared ceiling 10k→8,800→1,200 via injection |
| **Execution params for cached data** | `WORKFLOW_ENFORCEMENT.md:8.3` + `POSTTOOLUSE_SUPPLEMENT.md:4.4` | Access pointers, chunk bounds `start_page:50 end_page:100`, format targets |
| **Mandatory: allowedTools Task/Agent** | `WORKFLOW_ENFORCEMENT.md:9.1` + `POSTTOOLUSE_SUPPLEMENT.md:5.1` | Binary gate — without it, cannot spawn |
| **Mandatory: AgentDefinition triple** | `WORKFLOW_ENFORCEMENT.md:9.1` + `Exercise-2/agents.py` | `description` + `prompt` + `tools` |
| **Mandatory: model/max_tokens/messages** | `WORKFLOW_ENFORCEMENT.md:9.2` + `Exercise-1/agent_loop.py:79-84` | `client.messages.create` core payload |
| **Mandatory: stop_reason check** | `WORKFLOW_ENFORCEMENT.md:9.3` + `Exercise-1/agent_loop.py:89-113` | Authoritative loop control |
| **Optional: system / tool_choice / context_instructions / raw_data** | `WORKFLOW_ENFORCEMENT.md:9` + `POSTTOOLUSE_SUPPLEMENT.md:5` | Context-dependent only |
| **Summary reference table** | `WORKFLOW_ENFORCEMENT.md:9.4` + `POSTTOOLUSE_SUPPLEMENT.md:5` summary | 8-row mandatory vs optional matrix |

---

### 6f) Pattern 5 — Subagent-Scoped Pre/PostToolUse: Least-Privilege RBAC (NEW)

> Scoped hooks in `AgentDefinition` frontmatter fire only for that worker — blanket coordinator hooks would violate least-privilege. See `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md:1-3` + `FDE_PERSPECTIVE.md:5` + `WORKFLOW_ENFORCEMENT.md:6.5`.

| Concept | Pointer | Note |
|---|---|---|
| **Core definition (scoped vs global)** | `Exercise-3/hooks.py:441-476` `SUBAGENT_HOOKS_EXAMPLE` + `SUBAGENT_SCOPED_SUPPLEMENT.md:1-2` | `AgentDefinition(hooks={PreToolUse:[{matcher}]})` — only that worker's tool calls |
| **Scoped handler registry** | `Exercise-3/hooks.py:SCOPED_PRE_TOOL_USE_HANDLERS` / `SCOPED_POST_TOOL_USE_HANDLERS` | `_scoped_procurement_cap` / `_scoped_nda_redline_gate` / `_scoped_reporting_sql_guard` / `_scoped_sandbox_token_injection` / `_scoped_hr_benefits_redaction` etc. |
| **Business 1 — Tiered spending caps ($500 vs $25)** | `hooks.py:procurement_subagent` + `SUBAGENT_SCOPED_SUPPLEMENT.md:3.1` + `FDE_PERSPECTIVE.md:5.1` | `PreToolUse` on `create_purchase_order`: `if amount>500 → block → ServiceNow` — procurement vs support |
| **Business 2 — Legal redlining (NDA indemnification)** | `hooks.py:nda_review_subagent` + `SUBAGENT_SCOPED_SUPPLEMENT.md:3.2` | `PreToolUse` on `Edit`: blocks `indemnif`/`hold harmless`/`unlimited liability` — boilerplate only |
| **Business 3 — HR vs directory PII (GDPR)** | `hooks.py:hr_benefits_subagent`/`it_directory_subagent` + `SUBAGENT_SCOPED_SUPPLEMENT.md:3.3` | Scoped `PostToolUse` on `query_employee_db` — entitlement-gated salary vs stripped payroll/SSN (`PII_PATTERNS`) |
| **Technical 1 — SQL read-only vs migration** | `hooks.py:reporting_subagent` + `SUBAGENT_SCOPED_SUPPLEMENT.md:3.4` + `FDE_PERSPECTIVE.md:1.3` | `PreToolUse` on `execute_sql`: `DROP/ALTER/UPDATE/DELETE` blocked via AST; migration enforces lock timeout |
| **Technical 2 — Log compression vs fast search** | `hooks.py:log_analyzer_subagent` + `SUBAGENT_SCOPED_SUPPLEMENT.md:3.5` | Scoped `PostToolUse` on `query_logs`: MB traces → 10-line distribution via `updatedToolOutput`; status checker passthrough |
| **Technical 3 — Sandbox token injection** | `hooks.py:untrusted_code_evaluator` + `SUBAGENT_SCOPED_SUPPLEMENT.md:3.6` | Scoped `PreToolUse` on `bash_execute`: provision ephemeral Docker + inject `sandbox_endpoint`/`auth_token` (network isolated) |
| **FDE RBAC matrix (6 personas)** | `SUBAGENT_SCOPED_SUPPLEMENT.md:4` + `FDE_PERSPECTIVE.md:5.3` | Procurement/NDA/HR/IT/reporting/log vs counterpart — scoped Pre/PostToolUse table |
| **Scoped vs global vs lifecycle table** | `SUBAGENT_SCOPED_SUPPLEMENT.md:5` + `FDE_PERSPECTIVE.md:5` | When to use scoped vs coordinator vs SubagentStart/Stop |
| **SDK registration syntax (scoped)** | `SUBAGENT_SCOPED_SUPPLEMENT.md:1` + `FDE_PERSPECTIVE.md:5.3` + `hooks.py:199-211` | `ClaudeCodeOptions(agents={procurement_subagent: AgentDefinition(hooks={...})})` |
| **FDE enterprise deployment pattern** | `Exercise-3/FDE_PERSPECTIVE.md:1-6` | 5 hook categories as integration points: cost gating, HIPAA, OTel, QA, RBAC + end-to-end diagram |
| **Supplement documents** | `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md` + `Exercise-3/FDE_PERSPECTIVE.md` | Scoped 6 patterns (§3) + FDE 5 categories (§1-5) — full reference |

### 6g) FDE Perspective — 6 Hook Categories as Enterprise Integration Points (incl. auto-conversion)

| FDE Concern | Code Pointer | Doc Pointer |
|---|---|---|
| Runaway tenant spawning gate | `hooks.py:282-314` `Agent/Task` branch | `FDE_PERSPECTIVE.md:1.1` |
| DoA / $500 transaction gate | `gate.py:65-95` + `hooks.py:138-164` billing cap | `FDE_PERSPECTIVE.md:1.2` |
| SQL write defense (AST) | `hooks.py:reporting_subagent` `execute_sql` | `FDE_PERSPECTIVE.md:1.3` |
| PII/HIPAA redaction | `hooks.py:320-325` `PII_PATTERNS` | `FDE_PERSPECTIVE.md:2.1` |
| Context window optimization | `hooks.py:430-435` pruning | `FDE_PERSPECTIVE.md:2.2` |
| Provenance envelope | `hooks.py:393-418` | `FDE_PERSPECTIVE.md:2.3` |
| OTel span propagation | `hooks.py:84-118` | `FDE_PERSPECTIVE.md:3.1` |
| Tenant isolation & SLA | `hooks.py:84-118` + `gate.py:27-46` | `FDE_PERSPECTIVE.md:3.2` |
| Ephemeral resource pointers | `hooks.py:54` `additionalContext` | `FDE_PERSPECTIVE.md:3.3` |
| Schema / Pydantic validation | `hooks.py:120-260` | `FDE_PERSPECTIVE.md:4.1` |
| Disclosure enforcer | `hooks.py:120-260` | `FDE_PERSPECTIVE.md:4.2` |
| Test suite gate | `hooks.py:120-260` | `FDE_PERSPECTIVE.md:4.3` |
| Least-privilege RBAC | `hooks.py:441-476` | `FDE_PERSPECTIVE.md:5` + `SUBAGENT_SCOPED_SUPPLEMENT.md:4` |

### 6h) Stop → SubagentStop Auto-Conversion — Decentralized Declarative Policy (FDE) (NEW)

> `Stop` in subagent frontmatter auto-converts to `SubagentStop` at runtime — self-contained manifests (persona + tools + gates in one YAML). See `AUTOCONVERSION_SUPPLEMENT.md:1-5` + `FDE_PERSPECTIVE.md:6` + `WORKFLOW_ENFORCEMENT.md:6.6` + `hooks.py:642-760`.

| Concept | Pointer | Note |
|---|---|---|
| **Core definition (Stop → SubagentStop)** | `Exercise-3/hooks.py:642-670` `AUTO_CONVERSION_DOC` + `AUTOCONVERSION_SUPPLEMENT.md:1` | `hooks.Stop` in frontmatter → runtime `SubagentStop` with `{"subagent_id","final_message","output"}` |
| **Decentralization principle** | `Exercise-3/hooks.py:FDE_DECLARATIVE_FRONTMATTERS` + `AUTOCONVERSION_SUPPLEMENT.md:2` | Persona + tools + gates in one manifest vs monolithic coordinator exit listeners |
| **FDE declarative manifests (6 + chained)** | `Exercise-3/hooks.py:FDE_DECLARATIVE_FRONTMATTERS` | `procurement_delegated_authority` / `legal_redline_verification` / `support_crm_compliance` / `sandboxed_codegen_gate` / `sandbox_teardown` / `schema_provenance_gate` / `chained_validations` |
| **Business 1 — Procurement $10k SAP/Coupa** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["procurement_delegated_authority"]` + `AUTOCONVERSION_SUPPLEMENT.md:3.1` + `FDE_PERSPECTIVE.md:6.1` | `Stop: python procurement_authority_gate.py --threshold 10000` → `block` → ServiceNow/PagerDuty |
| **Business 2 — Legal redline (AST/regex)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["legal_redline_verification"]` + `AUTOCONVERSION_SUPPLEMENT.md:3.2` + `FDE_PERSPECTIVE.md:6.2` | `Stop: legal_redline_gate.py --check indemnification,liability_cap` → `block` + feed missing clause |
| **Business 3 — Support CRM audit (Zendesk/Salesforce)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["support_crm_compliance"]` + `AUTOCONVERSION_SUPPLEMENT.md:3.3` + `FDE_PERSPECTIVE.md:6.3` | `Stop: crm_audit_gate.py --check audit_id,resolution_tags` → `block` → protects SLA/CSAT |
| **Technical 1 — Sandboxed pytest/ruff** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandboxed_codegen_gate"]` + `AUTOCONVERSION_SUPPLEMENT.md:4.1` + `FDE_PERSPECTIVE.md:6.4` | `Stop: "pytest tests/ -q && ruff check ."` → non-zero → `block` + `stderr` into subagent array |
| **Technical 2 — Sandbox teardown & secret revocation** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandbox_teardown"]` + `AUTOCONVERSION_SUPPLEMENT.md:4.2` + `FDE_PERSPECTIVE.md:6.5` | `Stop: terraform destroy && aws iam delete-access-key` → SOC2 hygiene, even on crash |
| **Technical 3 — Schema & provenance (Pydantic)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["schema_provenance_gate"]` + `AUTOCONVERSION_SUPPLEMENT.md:4.3` + `FDE_PERSPECTIVE.md:6.6` | `Stop: validate_schema_provenance.py --schema Finding --require source_url,page_number` → exact traceback |
| **Chained validations YAML** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["chained_validations"]` + `AUTOCONVERSION_SUPPLEMENT.md:5` + `FDE_PERSPECTIVE.md:6.7` | Single `Stop` with 3 `command` entries; each `block` aggregates; `Stop` in coordinator is still `Stop` |
| **Lifecycle (end_turn → gate → allow/block)** | `Exercise-3/hooks.py:120-260` + `AUTOCONVERSION_SUPPLEMENT.md:1` | Same as `SubagentStop` — decentralized declaration, same deterministic gate |
| **Supplement document** | `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md` | 6 FDE patterns + chaining + decentralization principle — full reference (companion to §6.6) |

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

### 6i) Unified Configuration `ClaudeCodeOptions(hooks={...})` — Production Deployment Contract (FDE) (NEW)

> Unified manifest is the enterprise sign-off — not syntax. Enforces deterministic exception across entire lifecycle. See `UNIFIED_CONFIG_SUPPLEMENT.md:1-5` + `FDE_PERSPECTIVE.md:7` + `WORKFLOW_ENFORCEMENT.md:6.7` + `hooks.py:795-860`.

| Concept | Pointer | Note |
|---|---|---|
| **Unified deployment contract** | `Exercise-3/hooks.py:795-860` `UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT` | `ClaudeCodeOptions(hooks={PreToolUse,PostToolUse,SubagentStart,SubagentStop} + agents:{scoped + Stop})` |
| **Business 1 — ERP spend ($500 → ServiceNow + PO gate)** | `hooks.py:UNIFIED_HOOKS_CONFIG:PreToolUse:create_purchase_order` + `SubagentStop` + `gate.py:65-95` | Delegated authority immutable in code; PO number validation before finalize |
| **Business 2 — GDPR/HIPAA + EU residency** | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:query_employee_db + SubagentStart` + `PII_PATTERNS` | `SubagentStart` injects EU residency, `PostToolUse` scrubs before history (SOC2 edge) |
| **Business 3 — SLA/CSAT (tier → block)** | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart/SubagentStop` | CRM tier → SLA injection; audit ID missing → `block` → re-enter loop |
| **Technical 1 — OTel APM (trace → flame)** | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart + PostToolUse:Agent` | Child span + latency/status logging — no prompt pollution |
| **Technical 2 — Context + provenance** | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:Agent + SubagentStop` | Prune boilerplate + bind `source_url/page_number` → audit missing citations |
| **Technical 3 — Sandbox + regression + teardown** | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart + SubagentStop` | Provision container → `pytest && ruff` gate → teardown + IAM revoke even on crash |
| **Error rollbacks (sanitized error_code)** | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:execute_sql + SubagentStop` + `UNIFIED_CONFIG_SUPPLEMENT.md:5` | `Traceback` → `INVALID_FILTER` + rollback verification → `block` until compensation |
| **Supplement document** | `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md` | 6 holistic use cases + error rollbacks + wiring — full reference (companion to §6.7) |

---

## Artifact graph

```
WORKFLOW_ENFORCEMENT.md              ← narrative + code excerpts — now §6.7 unified contract + §8-9 supplement added
CODE_MAPPING_POINTER.md               ← this file — table lookup (now 6b/6d/6e/6f/6g/6h/6i + Exercise-4 expanded)
Exercise-3/tools.py                   ← TOOLS + mock DB + _process_refund_impl
Exercise-3/gate.py                    ← SessionState + gates + SDK_HOOKS_EXAMPLE
Exercise-3/handoff.py                 ← HandoffSummary (5 fields) + examples
Exercise-3/hooks.py                   ← all hook handlers + UNIFIED_HOOKS_CONFIG + FDE_UNIFIED_DEPLOYMENT_CONTRACT + PII_PATTERNS/ERROR_SIGNATURES + 6-pattern PostToolUse + 6-gate SubagentStop + 6 scoped personas (SUBAGENT_HOOKS_EXAMPLE + SCOPED_*_HANDLERS) + 6+1 auto-conversion manifests (FDE_DECLARATIVE_FRONTMATTERS)
Exercise-3/POSTTOOLUSE_SUPPLEMENT.md  ← 6 PostToolUse patterns + isolation + mandatory/optional params (companion to §6.2/§8/§9)
Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md ← 6 SubagentStop completion gates (3 business: SEC/MSA/ticket + 3 technical: schema/provenance/pytest) + lifecycle + hook-vs-hook table (companion to §6.4)
Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md ← 6 subagent-scoped least-privilege patterns (3 business + 3 technical) + RBAC matrix (companion to §6.5)
Exercise-3/AUTOCONVERSION_SUPPLEMENT.md ← 6 FDE declarative Stop→SubagentStop patterns (3 business: SAP $10k/legal redline/CRM audit + 3 technical: pytest/ruff/sandbox teardown/schema provenance) + chained YAML + decentralization principle (companion to §6.6)
Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md ← NEW — 6 holistic unified `ClaudeCodeOptions(hooks={...})` patterns (3 business: ERP $500/PO gate · GDPR+EU · SLA/CSAT + 3 technical: OTel · context+provenance · sandbox+regression+teardown) + error rollbacks (companion to §6.7)
Exercise-3/FDE_PERSPECTIVE.md         ← FDE 7-category deployment view: cost gating, HIPAA/context, OTel/tenant, QA, RBAC, Stop→SubagentStop (§6), unified contract (§7) + end-to-end patterns (companion to §6.7)
Exercise-3/agent.py                   ← dispatch + 3 tests + live loop
Exercise-3/handoff_output.json        ← generated unified handoff
Exercise-4/tools.py                   ← 6 tools: tool_a (epoch+numeric) / tool_b (ISO+English) / tool_c (DD/MM/YYYY+single-char) + aml_check / transfer_funds / process_refund
Exercise-4/gate.py                    ← SessionState (aml_passed/is_aml_verified) + ENFORCEMENT_SPECTRUM (95% vs 100%)
Exercise-4/hooks.py                   ← handle_post_tool_use (ISO+English normalisation) + handle_pre_tool_use (threshold $500 + AML) + STATUS_MAP/DD_MM_YYYY_RE + UNIFIED_HOOKS_CONFIG
Exercise-4/agent.py                   ← dispatch_tool (Pre→impl→Post + _executed proof) + 6 tests (chaos/normalisation/consistent/threshold/AML/combined) + live loop
Exercise-4/README.md                  ← full architecture, hook directions, verification, exam traps
```

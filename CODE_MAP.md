# CCAR-F Code Map — All Exercises Step → File:Line

> **Purpose:** One-page lookup from exam concept → exact `file:line`. Open with `code <file>:<line>` or Cmd+Click in VS Code. Covers all 5 exercises (Exercises 1–5) — use alongside `WORKFLOW_ENFORCEMENT.md` and `CODE_MAPPING_POINTER.md` (Exercise-3 deep dive).

**How to use:** `file:line` is authoritative implementation. Tables are sorted by exam step order.

---

## 0) Global — Exercise index

| Exercise | Topic | Entry file | Run (mock, no key) |
|---|---|---|---|
| 1 | Multi-Tool Agent Loop (Messages API, stop_reason lifecycle) | `Exercise-1/agent_loop.py:1` | `cd Exercise-1 && python agent_loop.py` |
| 2 | Subagent Invocation & Structured Metadata | `Exercise-2/coordinator.py:1` | `cd Exercise-2 && python coordinator.py` |
| 3 | Workflow Enforcement & Handoff (Prerequisite Gate) | `Exercise-3/agent.py:1` | `cd Exercise-3 && python agent.py` |
| 4 | Agent SDK Hooks — Normalisation & Policy Enforcement (Data Chaos) | `Exercise-4/agent.py:1` | `cd Exercise-4 && python agent.py` |
| 5 | Multi-Pass Code Review Pipeline — Attention Dilution Build Exercise | `Exercise-5/pipeline.py:1` | `cd Exercise-5 && python pipeline.py` |

---

## 1) Exercise-1 — Multi-Tool Agent Loop (Messages API) — 6 Steps

### 1a) Tool implementations + JSON Schema (Step 1)

| Concept | Pointer | Note |
|---|---|---|
| `calculator` impl | `Exercise-1/agent_loop.py:9-15` | `eval` stub |
| `web_search` impl (stub mock_db) | `Exercise-1/agent_loop.py:17-28` | `France → 68 million`, `Bitcoin → $67,000` |
| `TOOLS` JSON Schema | `Exercise-1/agent_loop.py:31-60` | `calculator {expression}` + `web_search {query}` |
| `calculator` input_schema | `Exercise-1/agent_loop.py:35-43` | `expression: string` required |
| `web_search` input_schema | `Exercise-1/agent_loop.py:48-57` | `query: string` required |

### 1b) Agentic loop lifecycle (Steps 2–6)

| Concept | Pointer | Note |
|---|---|---|
| **Step 2** — `client.messages.create` + `max_tokens` + `tools` + `messages` | `Exercise-1/agent_loop.py:79-84` | `model="claude-haiku-4-5-20251001"` |
| **Step 2** — `for iteration in range(max_iterations)` | `Exercise-1/agent_loop.py:77` | loop driver |
| **Step 3** — `stop_reason == "tool_use"` branch | `Exercise-1/agent_loop.py:89-110` | append assistant, exec tool, append tool_result |
| **Step 3** — append assistant `content` (tool_use blocks) | `Exercise-1/agent_loop.py:91` | `messages.append({"role":"assistant","content":response.content})` |
| **Step 3** — execute `block.name == "calculator"/"web_search"` | `Exercise-1/agent_loop.py:97-100` | dispatch |
| **Step 3** — append `tool_result` as USER | `Exercise-1/agent_loop.py:104-110` | `{"type":"tool_result","tool_use_id":block.id,"content":result}` |
| **Step 4** — `stop_reason == "end_turn"` → extract text | `Exercise-1/agent_loop.py:113-116` | `"".join(b.text for b in response.content if b.type=="text")` |
| **Step 4** — authoritative `stop_reason` check | `Exercise-1/agent_loop.py:85-86` | `print stop_reason + content types` |
| **Step 5** — sequential multi-tool prompt test | `Exercise-1/agent_loop.py:135` | `"Search for population of France, then calculate 15%"` |
| **Step 6** — safety cap `MAX_ITERATIONS` | `Exercise-1/agent_loop.py:63,122-124` | `20` fallback only, `stop_reason` is primary |
| Expected flow (tool_use → tool_use → end_turn) | `Exercise-1/agent_loop.py:135-138` comment | `web_search 68M → calculator 10200000 → end_turn` |

**Data flow:**
```
agent_loop.py:31  TOOLS schema
agent_loop.py:79  client.messages.create(model, max_tokens, tools, messages)
agent_loop.py:85  stop_reason (authoritative)
agent_loop.py:89  if tool_use → exec calculator/web_search → tool_result as USER (91/104)
agent_loop.py:113 if end_turn → final_text (116)
agent_loop.py:63  MAX_ITERATIONS safety cap only if end_turn never reached
```

---

## 2) Exercise-2 — Subagent Invocation & Structured Metadata — 6 Steps

### 2a) Step 1 — Hard gate: `allowedTools` must include `Task`/`Agent`

| Concept | Pointer | Note |
|---|---|---|
| `COORDINATOR_ALLOWED_TOOLS` | `Exercise-2/coordinator.py:55-60` | `["Read","WebSearch","Task","Agent"]` — Task/Agent required |
| Task/Agent compat comment | `Exercise-2/coordinator.py:53` | `v2.1.63 rename Task→Agent; include both` |
| `build_coordinator_options()` | `Exercise-2/coordinator.py:62-80` | verifies `Task`/`Agent` present |
| Hard-gate assertion | `Exercise-2/coordinator.py:237` | `assert "Task" in allowed or "Agent" in allowed` |
| Live SDK `ClaudeCodeOptions` shape | `Exercise-2/coordinator.py:75-79` | `allowed_tools=COORDINATOR_ALLOWED_TOOLS, agents={...}` |

### 2b) Step 2 — Scoped subagent definitions (`AgentDefinition`)

| Concept | Pointer | Note |
|---|---|---|
| `AgentDefinition` dataclass | `Exercise-2/agents.py:26-31` | `description + prompt + tools + model` |
| `WEB_SEARCH_AGENT` | `Exercise-2/agents.py:35-46` | `tools=["WebSearch","WebFetch"]`, prompt requires `source_url` |
| `DOCUMENT_ANALYSIS_AGENT` | `Exercise-2/agents.py:49-60` | `tools=["Read","Grep","Glob"]`, requires `page_number` |
| `SYNTHESIS_AGENT` | `Exercise-2/agents.py:63-73` | `tools=[]` reasoning-only, receives passed context |
| `AGENT_REGISTRY` | `Exercise-2/agents.py:76-80` | 3 agents registry |
| SDK triple requirement | `Exercise-2/agents.py:10-12` | comment: `description/prompt/tools` mandatory |

### 2c) Step 3 — Structured output: content vs metadata (`Finding`)

| Concept | Pointer | Note |
|---|---|---|
| `Finding` dataclass | `Exercise-2/models.py:14-31` | `claim/analysis` vs `source_url/document_name/page_number/confidence/retrieved_by` |
| `citation()` formatter | `Exercise-2/models.py:33-37` | `[doc, p.N](url)` |
| `FINDING_JSON_SCHEMA` | `Exercise-2/models.py:78-90` | required: `claim,source_url,document_name,confidence,retrieved_by` |
| `SynthesisClaim` / `SynthesisReport` | `Exercise-2/models.py:41-55` | final report types |
| `verify_attribution()` | `Exercise-2/models.py:57-71` | checks `source_url` + `document_name` + `page_number` for `file://` |

### 2d) Step 4 — Pass COMPLETE structured results (no stripping)

| Concept | Pointer | Note |
|---|---|---|
| Anti-pattern comment (stripping) | `Exercise-2/coordinator.py:155-158` | `claims_only = [f.claim for f in findings]` = BAD |
| Correct pass | `Exercise-2/coordinator.py:165` | `findings_json = json.dumps([f.to_dict() for f in findings])` |
| `mock_synthesis_agent` receives `list[Finding]` | `Exercise-2/coordinator.py:150-184` | preserves all metadata |
| Live coordinator prompt (paste full JSON) | `Exercise-2/coordinator.py:342-347` | `Task(..., prompt="Synthesize these findings: <PASTE FULL JSON>")` |

### 2e) Step 5 — Verify attribution (every claim → URL + page)

| Concept | Pointer | Note |
|---|---|---|
| `report.verify_attribution()` call | `Exercise-2/coordinator.py:266-273` | `passed, errors` |
| Failure demo (stripped → 8 errors) | `Exercise-2/coordinator.py:281-295` + `Exercise-2/TEST_LOGS.md:118-126` | `SynthesisClaim(source_url="")` → 8 errors |
| Test suite | `Exercise-2/test_two_examples.py` | 2 examples + live sanity |
| Attribution log proof | `Exercise-2/TEST_LOGS.md:113-114` | `✓ PASS: All claims attributed` |

### 2f) Step 6 — Parallel `Task` invocation (latency = max, not sum)

| Concept | Pointer | Note |
|---|---|---|
| `run_parallel_research` | `Exercise-2/coordinator.py:189-224` | `asyncio.gather(web, doc)` |
| Parallel gather | `Exercise-2/coordinator.py:214-217` | `await asyncio.gather(mock_web_search_agent, mock_document_analysis_agent)` |
| Timing (0.40s vs 0.70s) | `Exercise-2/coordinator.py:219-221` | `max parallel vs sum sequential` |
| `fork_session` vs parallel Task table | `Exercise-2/README.md:186-193` | independent → parallel, dependent → sequential |

**Data flow:**
```
agents.py:35/49  WEB_SEARCH_AGENT + DOCUMENT_ANALYSIS_AGENT (scoped tools)
coordinator.py:55 COORDINATOR_ALLOWED_TOOLS must include Task/Agent (hard gate)
coordinator.py:189 run_parallel_research → asyncio.gather (parallel)
models.py:14     Finding {claim, source_url, document_name, page_number}
coordinator.py:165 pass COMPLETE findings JSON (no stripping) → mock_synthesis_agent:150
models.py:57     verify_attribution() → every claim cites URL+page
```

---

## 3) Exercise-3 — Workflow Enforcement & Handoff — Prerequisite Gate (Task 1.4)

> **Deep-dive mirror:** `CODE_MAPPING_POINTER.md` is the Exercise-3-exhaustive companion (6b/6d/6e/6f/6g/6h/6i + supplements). Pointers below are the exam-step subset; see that file for SDK hooks full surface.

### 3a) Step 1 — Three-tool dependency

| Concept | Pointer | Note |
|---|---|---|
| `TOOLS` (get_customer → process_refund) | `Exercise-3/tools.py:62-109` | `TOOLS` schema, `process_refund` desc:93 `Requires prior verification` |
| Mock DB (verified vs unverified) | `Exercise-3/tools.py:13-19` | `unverified@example.com: verified=False` |
| `get_customer` / `lookup_order` impl | `Exercise-3/tools.py:31-45` | pure functions |
| `_process_refund_impl` (only after gate) | `Exercise-3/tools.py:48-57` | `status:refunded`, only called at `gate.py:93-95` |

### 3b) Step 2 — Prerequisite gate (deterministic 0% vs prompt 92%)

| Concept | Pointer | Note |
|---|---|---|
| `SessionState` tracker | `Exercise-3/gate.py:27-46` | `verified`, `verified_customer_id`, `is_verified():45-46` |
| `session` singleton | `Exercise-3/gate.py:50` | global |
| `gated_get_customer` (sets ground truth) | `Exercise-3/gate.py:56-62` | marks verified only if DB `verified=True` |
| **Primary gate** `gated_process_refund` | `Exercise-3/gate.py:65-95` | `if not session.is_verified(): BLOCKED_BY_PREREQUISITE_GATE:78-84` |
| Customer-ID match | `Exercise-3/gate.py:87-91` | `CUSTOMER_MISMATCH` |
| Gate pass → real refund | `Exercise-3/gate.py:93-95` | `_process_refund_impl(...)` |
| `PreToolUse` SDK hook (same gate) | `Exercise-3/gate.py:145-165` | `decision:block` / `allow` |
| `ENFORCEMENT_SPECTRUM` (92% vs 100%) | `Exercise-3/gate.py:171-184` | prompt vs programmatic decision rule |
| Hook config | `Exercise-3/gate.py:109-142` | `SDK_HOOKS_EXAMPLE` |
| Dispatcher hook simulation | `Exercise-3/agent.py:37-66` | `dispatch_tool:40-46` → `BLOCKED_BY_HOOK` before impl |

**Data flow:**
```
tools.py:93   process_refund schema documents Requires prior get_customer
gate.py:27    SessionState defines ground truth
gate.py:56    gated_get_customer sets it
gate.py:65    gated_process_refund checks it before _process_refund_impl
gate.py:145   pre_tool_use_gate_hook = SDK spell
agent.py:40   dispatch_tool simulates hook → blocks before gated_process_refund
tools.py:48   _process_refund_impl unreachable when blocked
```

### 3c) Step 3 — 8% vs 0% bypass test

| Concept | Pointer | Note |
|---|---|---|
| `test_gate_blocks_bypass` | `Exercise-3/agent.py:72-136` | model skips, gate blocks, recovery succeeds |
| Bypass attempt | `Exercise-3/agent.py:91-95` | `process_refund` without prior `get_customer` |
| Block detection | `Exercise-3/agent.py:99-107` | `BLOCKED_BY_PREREQUISITE_GATE` / `BLOCKED_BY_HOOK` |
| Forced recovery | `Exercise-3/agent.py:118-133` | `get_customer → is_verified → retry → refunded` |
| Live loop | `Exercise-3/agent.py:315-371` | `run_live_loop:340-363` real model |

### 3d) Step 4 — Structured handoff (5 fields, no transcript)

| Concept | Pointer | Note |
|---|---|---|
| Header constraint | `Exercise-3/handoff.py:1-16` | human has ONLY handoff |
| `HandoffSummary` schema | `Exercise-3/handoff.py:25-34` | 5 fields + `concerns[]` |
| `is_complete()` validation | `Exercise-3/handoff.py:36-55` | `len≥20`, placeholder check, `refund_amount≥0` |
| `compile_handoff` factory | `Exercise-3/handoff.py:64-81` | requires all 5 |
| Single/multi examples | `Exercise-3/handoff.py:87-148` | `ORD-5001 $199.99`, 3 concerns `$498.99` |
| `SubagentStop` validates handoff | `Exercise-3/hooks.py:58-79` + `Exercise-3/agent.py:167-172,273` | `decision:block` if missing `customer_id`/`recommended_action` |

Field → line:
```
customer_id          handoff.py:39
conversation_summary handoff.py:41  len≥20 + no todo/placeholder
root_cause_analysis  handoff.py:43
refund_amount        handoff.py:45-46  ≥0; null if N/A
recommended_action   handoff.py:48
concerns[]           handoff.py:33,143
```

### 3e) Step 5 — Multi-concern: decompose + parallel + unified handoff

| Concept | Pointer | Note |
|---|---|---|
| User message (3 concerns) | `Exercise-3/agent.py:184-190` | return ORD-5001 + dispute ORD-5003 + address 123 New St |
| Decomposition list | `Exercise-3/agent.py:194-201` | `[return, billing_dispute, account_update]` |
| Parallel gather (shared verified) | `Exercise-3/agent.py:211-223` | `asyncio.gather(get_customer, lookup_order×2)` |
| Timing (max vs sum) | `Exercise-3/agent.py:224` | `0.15s parallel vs 0.45s sequential` |
| Gate-passed refund | `Exercise-3/agent.py:232-234` | `process_refund CUST-1001 199.99` passes |
| Handoff verification (all 3) | `Exercise-3/agent.py:249-258` | `ORD-5001 + ORD-5003 + 123 New St + concerns==3` |
| Failure message | `Exercise-3/agent.py:267` | omitted concern → poor experience |

For SDK hooks full surface (PreToolUse/PostToolUse/SubagentStart/SubagentStop/scoped/Stop→SubagentStop/unified config, 6 patterns each) → `CODE_MAPPING_POINTER.md:6` + `WORKFLOW_ENFORCEMENT.md:6` + `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md` + `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md` + `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md` + `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md` + `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md` + `Exercise-3/FDE_PERSPECTIVE.md`.

---

## 4) Exercise-4 — Agent SDK Hooks for Normalisation & Policy Enforcement (Data Chaos) — Your Prompt

> **Exam scenario:** Without normalisation, model must interpret 3 date formats + 3 status representations → inconsistent parsing across iterations. `PostToolUse` canonicalises before model sees; `PreToolUse` enforces deterministic policy before execution.

### 4a) Step 1 — Three chaos MCP tools (distinct date + status formats)

**Starter code → Python mapping:**

| Starter (JS) | Python impl | Pointer | Note |
|---|---|---|---|
| `function toolAHandler(){ return { customer_id:"C-001", created_at:1710489600, status:200 }}` | `tool_a_handler(customer_id="C-001")` | `Exercise-4/tools.py:32-41` | `created_at=1710504000` epoch seconds (`int`), `status=200` numeric, `source="ToolA"` |
| `function toolBHandler(){ return { order_id:"ORD-42", created_at:"2024-03-15T12:00:00Z", status:"active" }}` | `tool_b_handler(order_id="ORD-42")` | `Exercise-4/tools.py:43-51` | `created_at="2024-03-15T12:00:00Z"` ISO 8601 (`str` with `T`), `status="active"` English |
| `function toolCHandler(){ return { shipment_id:"SHP-7", created_at:"15/03/2024", status:"S" }}` | `tool_c_handler(shipment_id="SHP-7")` | `Exercise-4/tools.py:53-61` | `created_at="15/03/2024"` DD/MM/YYYY (`/` 3 parts), `status="S"` single-char |

| Concept | Pointer | Note |
|---|---|---|
| Structured object has `created_at` + `status` | `Exercise-4/tools.py:32-61` each handler | asserts in `agent.py:98-129`: A=`int`+`int`, B=`ISO`+`active`, C=`DD/MM/YYYY`+`len==1` |
| Raw chaos proof (bypasses hooks) | `Exercise-4/agent.py:99-102` | `from tools import tool_a/b/c_handler` direct calls |
| `TOOLS` chaos declarations | `Exercise-4/tools.py:102-129` | `tool_a_lookup` epoch+numeric desc, `tool_b_lookup` ISO+English, `tool_c_lookup` DD/MM/YYYY+single-char |
| `TOOL_IMPL` dispatch table | `Exercise-4/tools.py:166-173` | lambda wraps handlers |
| Policy tools (threshold + prerequisite) | `Exercise-4/tools.py:131-163` | `aml_check` (prerequisite), `transfer_funds` (gated), `process_refund` (threshold $500) |
| `aml_check_impl` (chaos date) | `Exercise-4/tools.py:77-86` | `created_at=1710504000` epoch, `status="pass"` — also normalised by PostToolUse |
| `transfer_funds_impl` / `_process_refund_impl` | `Exercise-4/tools.py:67-96` | real effects only after PreToolUse allow |

**Nudge → code:** Each tool returns structured object with at least `created_at` + `status` in own format (`tools.py:32,43,53`).

### 4b) Step 2 — PostToolUse normalisation (after execution, before model)

| Concept | Pointer | Note |
|---|---|---|
| `STATUS_MAP` | `Exercise-4/hooks.py:49-69` | `200→active, 404→not_found, S→shipped, P→pending, A→active, X→not_found, + pass-through active/pending/shipped` |
| `DD_MM_YYYY_RE` | `Exercise-4/hooks.py:71` | `re.compile(r"^\d{2}/\d{2}/\d{4}$")` |
| `_normalise_date` (epoch→ISO, DD/MM/YYYY→ISO, canonical Z) | `Exercise-4/hooks.py:73-102` | `datetime.fromtimestamp(*1000).isoformat().replace("+00:00","Z")` + `datetime(year,month,day,12,0,0,tz=UTC)` |
| `_normalise_status` (numeric/single-char→English) | `Exercise-4/hooks.py:104-116` | `STATUS_MAP[str(value).strip()]` |
| `handle_post_tool_use` (main hook) | `Exercise-4/hooks.py:118-175` | iterates `created_at/date/timestamp/updated_at` + `status`, returns `{"updatedToolOutput": json.dumps(normalised), "_normalised_dict": normalised}` |
| Records AML pass after execution | `Exercise-4/hooks.py:164-169` | `if tool_name=="aml_check" and status=="pass" → session.record_aml_pass(cid, check_id)` |
| `SessionState` AML fields | `Exercise-4/gate.py:23-49` | `aml_passed, aml_customer_id, is_aml_verified():36-37, record_aml_pass():39-42` |
| `UNIFIED_HOOKS_CONFIG` PostToolUse | `Exercise-4/hooks.py:250-255` | `PostToolUse` matcher `tool_a/b/c_lookup` + `aml_check` |
| `SDK_HOOKS_EXAMPLE` PostToolUse | `Exercise-4/gate.py:87-95` | same 4 matchers |
| `ENFORCEMENT_SPECTRUM` (100% vs 95%) | `Exercise-4/gate.py:62-81` | `PostToolUse normalises heterogenous (100%) vs prompt 92-95%` |

**JS starter equivalent (in docstring):**
```
hooks.py:118-134  if typeof created_at=="number" → new Date(created_at*1000).toISOString()
                 else if DD/MM/YYYY match → new Date(`${year}-${month}-${day}`).toISOString()
                 statusMap[status] → normalised.status
                 return {updatedToolOutput: normalised}
```

**Data flow:**
```
tools.py:32-61  raw chaos (epoch/ISO/DD/MM/YYYY + 200/active/S)
hooks.py:73     _normalise_date detects typeof int vs regex /^\d{2}\/\d{2}\/\d{4}$/ vs "T" in string
hooks.py:49     _normalise_status via STATUS_MAP
hooks.py:118    handle_post_tool_use (PostToolUse) → updatedToolOutput BEFORE model sees
gate.py:39      session.record_aml_pass (PostToolUse records after execution, before next PreToolUse)
```

### 4c) Step 3 — Consistent model view (query forces all three tools)

| Concept | Pointer | Note |
|---|---|---|
| Prompt forcing all three | `Exercise-4/agent.py:203-204` | `"Look up customer C-001, find their order ORD-42, and check shipment SHP-7 status."` |
| `dispatch_tool` normalises before return | `Exercise-4/agent.py:65-81` | `post = handle_post_tool_use(...); if updatedToolOutput → result = _normalised_dict` |
| Model sees ONLY canonical | `Exercise-4/agent.py:216` | `print model sees created_at + status` all `T` + `len>1` English |
| Verification invariant | `Exercise-4/agent.py:218-220` | `all_iso = all("T" in) ; all_readable = all(len>1 and in (active,pending,shipped,not_found,error))` |
| No day/month confusion | `Exercise-4/agent.py:221` | `DD/MM/YYYY → YYYY-MM-DD ISO` (`15/03/2024 → 2024-03-15T12:00:00Z`) |
| Test harness | `Exercise-4/agent.py:193-231` | `test_step3_consistent_model_view` |
| Raw vs canonical check | `Exercise-4/agent.py:172-181` | `if "1710489600" in a_created or c_status=="S" → FAIL` |

### 4d) Step 4 — PreToolUse threshold gate: `process_refund > $500` → escalation (before execution)

| Concept | Pointer | Note |
|---|---|---|
| `REFUND_THRESHOLD` | `Exercise-4/hooks.py:181` | `500.0` |
| `handle_pre_tool_use` threshold branch | `Exercise-4/hooks.py:208-222` | `if tool_name=="process_refund" and amount>500 → decision:block → ESC-{timestamp}` |
| Returns SDK shape | `Exercise-4/hooks.py:217-222` | `{"decision":"block","reason":"Refund exceeds $500...","blocked":True}` |
| Audit log | `Exercise-4/hooks.py:215-216` | `session.refund_escalations + tool_call_log blocked:true` |
| Dispatcher blocks before impl | `Exercise-4/agent.py:42-55` | `if decision:block → return BLOCKED_BY_HOOK + _executed:false` (tool NEVER executes) |
| Exam trap (PostToolUse cannot block) | `Exercise-4/gate.py:79` + `Exercise-4/hooks.py:199-202` | by then action already occurred |
| Test harness | `Exercise-4/agent.py:237-267` | `test_step4_refund_threshold:750 blocked, 200 allowed` |
| `_tool_exec_count` proof | `Exercise-4/agent.py:61, 252-257` | `count==0` when blocked, `count==1` when allowed |
| `UNIFIED_HOOKS_CONFIG` PreToolUse | `Exercise-4/hooks.py:245-249` | `matcher process_refund` |

**JS starter equivalent:**
```
hooks.py:183-192  if toolName=="process_refund" && amount>500 → {blocked:true, message:"Refund exceeds $500... Reference: ESC-" + Date.now()}
```

### 4e) Step 5 — PreToolUse prerequisite gate: `transfer_funds` requires `aml_check` pass (session-scoped, 100% vs 95%)

| Concept | Pointer | Note |
|---|---|---|
| `SessionState.is_aml_verified()` | `Exercise-4/gate.py:36-37` | `aml_passed and aml_customer_id is not None` |
| `record_aml_pass` | `Exercise-4/gate.py:39-42` | called from PostToolUse after aml_check pass |
| `handle_pre_tool_use` AML branch | `Exercise-4/hooks.py:225-235` | `if transfer_funds and !is_aml_verified() → COMPLIANCE BLOCK` |
| `aml_check` always allowed | `Exercise-4/hooks.py:238` | prerequisite source; PostToolUse records result |
| Dispatcher block | `Exercise-4/agent.py:42-55` | same path as threshold |
| Test harness (blocked without AML, allowed after) | `Exercise-4/agent.py:269-312` | `transfer_funds (no AML) blocked → aml_check C-001 pass → is_aml_verified True → transfer allowed` |
| `ENFORCEMENT_SPECTRUM` AML (95% vs 100%) | `Exercise-4/gate.py:70-73` | `prompt Always run aml_check 95% vs hook 0% failure — single missed = legal penalty` |
| Live loop | `Exercise-4/agent.py:413-461` | forces all three lookups + blocked refund/transfer |

**JS starter equivalent:**
```
hooks.py:193-197  amlState={passed:false}; if toolName=="transfer_funds" && !amlState.passed → {blocked:true, message:"COMPLIANCE BLOCK ... Run aml_check first."}
                 // PostToolUse on aml_check: if result.status=="pass" → amlState.passed=true
```

### 4f) Step 6 — Combined verification: blocked never executed, allowed after prerequisites

| Concept | Pointer | Note |
|---|---|---|
| `dispatch_tool` Pre→impl→Post pipeline | `Exercise-4/agent.py:42-83` | `handle_pre_tool_use → TOOL_IMPL → handle_post_tool_use → _executed flag` |
| `_tool_exec_count` invariant | `Exercise-4/agent.py:40-41,61` | increments only if PreToolUse allows |
| `test_step6_combined_verification` | `Exercise-4/agent.py:314-363` | `750 blocked + 200 allowed + no-AML blocked + after-AML allowed` + `exec_count {process_refund:1, transfer_funds:1}` |
| `test_decision_framework` | `Exercise-4/agent.py:365-374` | verifies `ENFORCEMENT_SPECTRUM` documents hooks 100% vs prompts prefs |
| Live Messages API loop | `Exercise-4/agent.py:413-461` | `Look up C-001 ORD-42 SHP-7 + refund 750 + transfer 10000` → hooks enforce live |
| Verification artifact | `Exercise-4/TEST_DATA.md` + `Exercise-4/TEST_DATA_ALL_CALLS.json` | canned hook outputs |

### 4g) Hook direction decision table (exam trap)

| Requirement | Correct hook | Why | Pointer |
|---|---|---|---|
| Normalise heterogeneous dates/statuses | `PostToolUse` | transforms **after** execution, before model sees via `updatedToolOutput` | `Exercise-4/hooks.py:118` |
| Enforce refund threshold / AML prerequisite | `PreToolUse` | blocks **before** execution via `decision:block` | `Exercise-4/hooks.py:183` |
| Using PostToolUse to block policy | **Wrong** — by then tool already executed | exam distractor | `Exercise-4/gate.py:79-80` |
| Using PreToolUse to transform view | **Wrong** — nothing to transform yet | exam distractor | `Exercise-4/hooks.py:118` vs `183` |

**Decision framework:**
```
gate.py:62   ENFORCEMENT_SPECTRUM: hooks 100% (deterministic, code gates) vs prompts 92-95% (probabilistic)
gate.py:70   Use hooks for 100% requirements: regulatory/AML, financial/$500, security, schema
gate.py:70   Use prompts for preferences: tone, ordering, phrasing
README.md:129 Rule: If requirement demands 100% (compliance/financial/schema), hooks are ONLY correct
```

---

## 5) Exercise-5 — Multi-Pass Code Review Pipeline — Attention Dilution Build Exercise (60 min)

> **Exam scenario:** 14-file single-pass baseline (diluted, contradictory forEach File_03 vs File_11) vs multi-pass structural fix (per-file local full attention + cross-file integration that batching alone misses). Same model, better architecture — not better prompts, not larger window. See `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:1-11` deep dive + `WORKFLOW_ENFORCEMENT.md:11`.

### 5a) Step 1 — loadCodebase (10+ files threshold)

| Concept | Pointer | Note |
|---|---|---|
| `load_codebase(dir_path: str) -> dict[str, str]` | `Exercise-5/pipeline.py:56-94` | Sorted `.ts`/`.js` scan, 10+ threshold, repeated-pattern scan via `find_duplicate_patterns` |
| Starter `loadCodebase(dirPath: string): Promise<Map>` (JS) | `Exercise-5/pipeline.py:61-72` docstring | `fs.readdirSync + filter .ts/.js + Map.set + console.log Loaded N` |
| Sample codebase 14 files | `Exercise-5/sample_codebase/File_01.ts:1`–`File_14.ts:1` (14 files, 17–34 lines each) | Mixed good/bugs + repeated `forEach` in `File_03`/`File_11`/`File_14`, SQL injection in `File_04/10/11/12/13/14` |
| 10+ threshold check | `Exercise-5/pipeline.py:84-88` | `if len<10: warn` else `✓ Scale threshold met` |
| Repeated pattern for contradiction test | `Exercise-5/pipeline.py:89-92` + `108-121` | `find_duplicate_patterns` scans `.forEach` + SQL injection |

### 5b) Step 2 — singlePassReview (baseline demonstrates dilution)

| Concept | Pointer | Note |
|---|---|---|
| `single_pass_review(codebase, use_live, client)` | `Exercise-5/pipeline.py:149-214` | ONE prompt concatenates all files `=== name ===\ncontent` join, `max_tokens: 4096` |
| Starter `singlePassReview(codebase: Map): Promise<ReviewResult[]>` (JS) | `Exercise-5/pipeline.py:154-167` docstring | `Array.from(entries).map(=== name ===).join + client.messages.create(claude-sonnet-5)` |
| Mocked dilution artefact `MOCKED_SINGLE_PASS_ISSUES` | `Exercise-5/pipeline.py:123-147` | `File_01-05: 3-4 issues detailed`, `File_06-09: 1-2 moderate`, `File_10-14: 0-1 superficial` (misses `File_10` SQLi/null + secret, `File_11` forEach) |
| Contradiction: forEach flagged early only | `Exercise-5/pipeline.py:123-147` (`File_03` flagged, `File_11/14` approved) | Exam `forEach` File 3 vs File 11 — `find_contradictions:543` detects |
| Early vs late symptom check | `Exercise-5/pipeline.py:208-211` | `early 3.0 vs late 0.8 (drop 2.2, 73%) → dilution observable` |
| Live path | `Exercise-5/pipeline.py:190-201` | Joins `all_code` + `messages.create` → `parse JSON array of {fileName, issues}` |

### 5c) Step 3 — perFileReview (local passes, consistent depth, structured)

| Concept | Pointer | Note |
|---|---|---|
| `FileReview` / `Issue` dataclass | `Exercise-5/pipeline.py:27-53` | `FileReview{fileName, issues[Issue{line, severity, description, category}], bugCount}` structured |
| `per_file_review(codebase, use_live, client)` | `Exercise-5/pipeline.py:261-342` | ONE prompt per file `=== name ===\ncontent`, `max_tokens: 2048`, `JSON {issues[{line, severity, description}]}` |
| Starter `perFileReview` + `interface FileReview` (JS) | `Exercise-5/pipeline.py:266-286` docstring | `for (const [name, content] of codebase) { client.messages.create(... "Return JSON with issues array") }` |
| Mocked consistent findings `MOCKED_PER_FILE_ISSUES` | `Exercise-5/pipeline.py:217-259` | `File_01-14: 3-4 each` — `File_10` SQLi+null+auth, `File_11` forEach+SQLi+null, `File_14` data flow+SQLi+null+forEach |
| Per-file full attention (nudge) | `Exercise-5/pipeline.py:314-327` | Each file gets full budget → `File_14 4 ≈ File_01 3` no drop-off |
| Consistency std dev | `Exercise-5/pipeline.py:326` | `avg 3.1, sd 0.26` (mocked multi-pass low) vs single-pass `sd 1.08` — lower = consistent |
| Live path | `Exercise-5/pipeline.py:307-318` | Loop over sorted files, `messages.create` per file → `json.loads(text)` → `FileReview` |

### 5d) Step 4 — crossFilePass (integration pass — what batching misses)

| Concept | Pointer | Note |
|---|---|---|
| `CrossFileIssue` dataclass | `Exercise-5/pipeline.py:58-66` | `{type: data_flow|api_consistency|pattern_inconsistency|import_chain, description, files[], severity}` |
| `cross_file_pass(codebase, per_file_results, ...)` | `Exercise-5/pipeline.py:371-436` | Builds `summary` + `extract_import_graph` → integration prompt → `CrossFileIssue[]` |
| Starter `crossFilePass(codebase, perFileResults): Promise<CrossFileIssue[]>` (JS) | `Exercise-5/pipeline.py:376-389` docstring | `summary = perFileResults.map(bugCount+desc).join + extractImportGraph + messages.create(Check for: data flow, API consistency, pattern)` |
| `extract_import_graph` helper | `Exercise-5/pipeline.py:96-111` | Regex `import.*from` / `require` → `dict[file, imports]` |
| `MOCKED_CROSS_FILE_ISSUES` (6 issues) | `Exercise-5/pipeline.py:344-369` | `pattern_inconsistency` forEach `File_03/11/14`, `data_flow` `.value vs .data` `File_12/14`, `api_consistency` silent catch vs throw `File_06/08/14`, param order `File_13/07`, `import_chain` db hotspot `File_04`, null propagation `File_01/03/11/13/14` |
| Exam trap: batching without integration | `Exercise-5/pipeline.py:433-435` | `6 cross-file issues — invisible to per-file local passes alone` |

### 5e) Step 5 — compareResults (quantitative proof structural fix)

| Concept | Pointer | Note |
|---|---|---|
| `compare_results(single_pass, multi_pass) -> dict` | `Exercise-5/pipeline.py:443-501` | Per-file table + `total 25 vs 43 (+72%)` + `mean 1.79 vs 3.07` + `std dev 1.08 vs 0.26` |
| Starter `compareResults(singlePass, multiPass)` (JS) | `Exercise-5/pipeline.py:448-461` docstring | `console.log per file + stdDev(spCounts) vs stdDev(mpCounts)` |
| Drop-off analysis early vs late | `Exercise-5/pipeline.py:478-488` | `early 3.0→late 0.8 drop 2.2 (73%)` vs multi `early 3.0→late 3.2 drop -0.2 → disappears` |
| `std_dev(values)` helper | `Exercise-5/pipeline.py:116-121` | `sqrt(mean((x-mean)^2))` |
| Proof message | `Exercise-5/pipeline.py:493-497` | `✓ Multi-pass sd 0.26 < single 1.08 — same model, better architecture` |

### 5f) Step 6 — findContradictions (artefacts Document)

| Concept | Pointer | Note |
|---|---|---|
| `find_contradictions(results, codebase) -> list[str]` | `Exercise-5/pipeline.py:543-611` | Scans `find_duplicate_patterns` → flagged in early but approved in late |
| Starter `findContradictions(results, codebase): string[]` (JS) | `Exercise-5/pipeline.py:548-563` docstring | `patternFiles.filter(flagged) → notFlagged → push Pattern flagged in [] but approved in []` |
| `find_duplicate_patterns(codebase) -> dict[pattern, files]` | `Exercise-5/pipeline.py:108-121` | Scans `.forEach` + SQL injection via regex → `forEach_files = [n for n, c if ".forEach" in c]` |
| forEach File_03 vs File_11 artefact | `Exercise-5/pipeline.py:591-599` | `foreach_in_codebase = [.forEach...], flagged_single vs not_flagged → Pattern flagged in [File_02, File_03] but approved in [File_11, File_14]` |
| SQL injection missed late | `Exercise-5/pipeline.py:602-609` | `sql_flagged vs sql_missed → flagged in [File_04] but missed in [File_10/11/12/13/14]` |
| Multi-pass resolves | `Exercise-5/pipeline.py:611-614` + `run_demo: deep` | `multi_flagged 4 vs single 2` — consistent evaluation |
| Runner step 6 verification | `Exercise-5/pipeline.py:555-580` in `run_demo` | Prints `Single-pass contradictions (3)` + `forEach flagged: single vs multi` |

### 5g) Runner — 6-step mocked demo + live loop

| Concept | Pointer | Note |
|---|---|---|
| `run_demo(dir_path, use_live)` | `Exercise-5/pipeline.py:618-727` | `load → single → perFile → cross → compare → contradictions`, 6 PASS checks |
| 6 PASS checks | `Exercise-5/pipeline.py:687-698` | `10+ files`, `dilution early vs late >=2`, `structured + all >=2`, `cross >=3`, `multi sd < single sd`, `contradictions >=1` |
| Overall verdict + artifact | `Exercise-5/pipeline.py:700-707` + `712-718` | `Overall: ✓ ALL PASS`, `comparison_output.json` written |
| Live `client.messages.create` loop | `Exercise-5/pipeline.py:643-655` (`use_live` branch in each step) | `model="claude-haiku-4-5-20251001"` (or sonnet when live), `max_tokens` per step |
| CLI `argparse` | `Exercise-5/pipeline.py:724-728` | `--live`, `--dir DIR_PATH`, `--model claude-haiku-4-5-20251001` |

**Data flow:**
```
pipeline.py:56  load_codebase(sorted .ts/.js, 10+ threshold, find_duplicate_patterns:108)
pipeline.py:123 MOCKED_SINGLE_PASS_ISSUES (early 3-4 detailed, late 0-1 superficial, forEach only early)
pipeline.py:149 single_pass_review(concatenate allCode → ONE prompt, mocked dilution)
pipeline.py:217 MOCKED_PER_FILE_ISSUES (3-4 each, consistent, File_11 forEach now flagged)
pipeline.py:261 per_file_review(ONE prompt per file → FileReview{bugCount, issues[]})
pipeline.py:96  extract_import_graph(import regex) → dict[File, imports]
pipeline.py:344 MOCKED_CROSS_FILE_ISSUES (6: forEach inconsistency, .value vs .data, silent vs throw, param order, db hotspot, null propagation)
pipeline.py:371 cross_file_pass(summary + import graph → CrossFileIssue[])
pipeline.py:443 compare_results(per-file table, total +72%, sd 0.26 vs 1.08, drop-off 2.2 → -0.2)
pipeline.py:108 find_duplicate_patterns(.forEach + SQLi scan)
pipeline.py:543 find_contradictions(flagged vs approved → 3 artefacts, forEach File_03 vs File_11)
pipeline.py:618 run_demo(6 PASS checks → comparison_output.json)
```

---

## 6) Cross-Exercise — Supplements & Verification

| Artifact | Pointer | Use |
|---|---|---|
| `WORKFLOW_ENFORCEMENT.md` | `WORKFLOW_ENFORCEMENT.md:1-1184` | narrative + code excerpts §1-11 (now §11 task decomposition: fixed vs dynamic + attention dilution) |
| `CODE_MAPPING_POINTER.md` | `CODE_MAPPING_POINTER.md:1-334` | Exercise-3 exhaustive hook tables 6b-6i |
| `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md` | `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md:1-6` | 6 PostToolUse patterns + isolation + mandatory/optional params |
| `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md` | `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md:1-7` | 6 SubagentStop QA gates |
| `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md` | `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md:1-5` | 6 scoped least-privilege patterns + RBAC matrix |
| `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md` | `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md:1-5` | 6 FDE Stop→SubagentStop declarative gates + chaining |
| `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md` | `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md:1-6` | 6 unified `ClaudeCodeOptions(hooks={...})` holistic lifecycles |
| `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md` | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:1-11` | **NEW** — Fixed sequential pipelines (prompt chaining) vs dynamic adaptive decomposition + attention dilution multi-pass fix (per-file + integration) + 14-file example + 4 exam traps + practice scenario (D correct) + §11 complete line-by-line breakdown (verbatim source) |
| `Exercise-3/FDE_PERSPECTIVE.md` | `Exercise-3/FDE_PERSPECTIVE.md:1-7` | 7 hook categories as enterprise integration points |
| `Exercise-4/DETAILED_REPORT_2000.md` | `Exercise-4/DETAILED_REPORT_2000.md` | 2000-word exam report |
| `Exercise-4/TEST_DATA_FULL.md` | `Exercise-4/TEST_DATA_FULL.md` | full hook execution logs |

---

## 6) Cross-Exercise — Supplements & Verification (renumbered from old §5)

| Artifact | Pointer | Use |
|---|---|---|
| `WORKFLOW_ENFORCEMENT.md` | `WORKFLOW_ENFORCEMENT.md:1-1194` | narrative + code excerpts §1-11 (now §11 task decomposition: fixed vs dynamic + attention dilution) |
| `CODE_MAPPING_POINTER.md` | `CODE_MAPPING_POINTER.md:1-334` | Exercise-3 exhaustive hook tables 6b-6i |
| `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md` | `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md:1-6` | 6 PostToolUse patterns + isolation + mandatory/optional params |
| `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md` | `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md:1-7` | 6 SubagentStop QA gates |
| `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md` | `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md:1-5` | 6 scoped least-privilege patterns + RBAC matrix |
| `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md` | `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md:1-5` | 6 FDE Stop→SubagentStop declarative gates + chaining |
| `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md` | `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md:1-6` | 6 unified `ClaudeCodeOptions(hooks={...})` holistic lifecycles |
| `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md` | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:1-11` | **NEW** — Fixed sequential pipelines vs dynamic adaptive + attention dilution multi-pass fix + 14-file example + 4 exam traps + practice scenario D + §11 verbatim line-by-line breakdown |
| `Exercise-3/FDE_PERSPECTIVE.md` | `Exercise-3/FDE_PERSPECTIVE.md:1-7` | 7 hook categories as enterprise integration points |
| `Exercise-5/pipeline.py` | `Exercise-5/pipeline.py:1-728` | **NEW** — 6-step multi-pass pipeline: load 14 files (10+), single-pass diluted, per-file local, cross-file integration, compare (std dev), contradictions (forEach) |
| `Exercise-5/sample_codebase/` | `Exercise-5/sample_codebase/File_01.ts:1`–`File_14.ts:1` | 14 .ts files with repeated `forEach`/`SQLi`/null patterns + import chains |
| `Exercise-4/DETAILED_REPORT_2000.md` | `Exercise-4/DETAILED_REPORT_2000.md` | 2000-word exam report |
| `Exercise-4/TEST_DATA_FULL.md` | `Exercise-4/TEST_DATA_FULL.md` | full hook execution logs |

---

## 7) Run & Verify — All exercises

| Command | File:Line | Expected |
|---|---|---|
| `cd Exercise-1 && python agent_loop.py` | `Exercise-1/agent_loop.py:126-138` | `TOOLS=[calculator,web_search]`; mocked flow search→calculate→end_turn |
| `cd Exercise-2 && python coordinator.py` | `Exercise-2/coordinator.py:356-360` | 4 claims PASS attribution + parallel 0.40s vs 0.70s |
| `cd Exercise-3 && python agent.py` | `Exercise-3/agent.py:281-310` `run_demo()` | 3 PASS: gate blocks bypass, handoff 5 fields, multi-concern 3/3 |
| `cd Exercise-4 && python agent.py` | `Exercise-4/agent.py:380-407` `run_demo()` | 7 PASS: chaos + normalisation + consistent + threshold + AML + combined + framework |
| `cd Exercise-5 && python pipeline.py` | `Exercise-5/pipeline.py:618-727` `run_demo()` | 6 PASS: 10+ files ✓, dilution early 3.0 vs late 0.8, per-file sd 0.26, cross 6 issues, contradictions ≥1 (forEach) |
| `cd Exercise-1 && python agent_loop.py --live` / `Exercise-2/coordinator.py --live` / `Exercise-3/agent.py --live` / `Exercise-4/agent.py --live` / `Exercise-5/pipeline.py --live` | `...:run_live_loop` / `pipeline.py:190-318` | real `ANTHROPIC_API_KEY` → gate/normalisation + multi-pass enforced with model (see `WORKFLOW_ENFORCEMENT.md:6,11` live diagrams) |

**Quick open in VS Code:**
```bash
code WORKFLOW_ENFORCEMENT.md CODE_MAP.md CODE_MAPPING_POINTER.md

# Exercise-1
code Exercise-1/agent_loop.py:31    # TOOLS
code Exercise-1/agent_loop.py:79    # messages.create
code Exercise-1/agent_loop.py:89    # stop_reason tool_use branch

# Exercise-2
code Exercise-2/models.py:14        # Finding (content vs metadata)
code Exercise-2/agents.py:35        # WEB_SEARCH_AGENT
code Exercise-2/coordinator.py:55   # allowedTools Task/Agent gate
code Exercise-2/coordinator.py:189  # parallel gather

# Exercise-3
code Exercise-3/gate.py:65          # prerequisite gate
code Exercise-3/handoff.py:25       # HandoffSummary
code Exercise-3/hooks.py:58         # SubagentStop

# Exercise-4 — data chaos (your prompt)
code Exercise-4/tools.py:32         # tool_a_handler epoch+numeric
code Exercise-4/tools.py:43         # tool_b_handler ISO+English
code Exercise-4/tools.py:53         # tool_c_handler DD/MM/YYYY+single-char
code Exercise-4/hooks.py:118        # PostToolUse normalisation (ISO+English)
code Exercise-4/hooks.py:183        # PreToolUse threshold+AML gates
code Exercise-4/gate.py:23          # SessionState AML
code Exercise-4/agent.py:92         # Step 1 chaos test
code Exercise-4/agent.py:42         # dispatch Pre→impl→Post

# Exercise-5 — multi-pass code review (attention dilution)
code Exercise-5/pipeline.py:56      # Step 1 load_codebase (10+ files, 14)
code Exercise-5/pipeline.py:149     # Step 2 single_pass_review (diluted baseline)
code Exercise-5/pipeline.py:261     # Step 3 per_file_review (consistent structured)
code Exercise-5/pipeline.py:371     # Step 4 cross_file_pass (integration)
code Exercise-5/pipeline.py:443     # Step 5 compare_results (std dev + drop-off)
code Exercise-5/pipeline.py:543     # Step 6 find_contradictions (forEach artefact)
code Exercise-5/sample_codebase/File_03.ts:1  # forEach flagged
code Exercise-5/sample_codebase/File_11.ts:1  # forEach identical but approved (contradiction)
```

---

## 5A) Task Decomposition — Fixed vs Dynamic + Attention Dilution (Exam Supplement)

> **New:** Task decomposition strategies are an exam-tested agentic pattern separate from hooks. See `WORKFLOW_ENFORCEMENT.md:11` summary + `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md` deep dive.

| Concept | Pointer | Note |
|---------|---------|------|
| Fixed sequential pipeline (prompt chaining) — predictable, structured | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:2` + `WORKFLOW_ENFORCEMENT.md:11.1` | Predetermined steps, output N → input N+1, never adapts. Best for code review, document processing, extraction, compliance. **Advantages:** consistent/reliable, easy to debug/monitor. **Limits:** cannot adapt to unexpected findings. |
| Code review pipeline example (fixed) | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:2` · `Exercise-3/agent.py:194-223` + `handoff.py:109-148` · `Exercise-1/agent_loop.py:79-110` | Per-file local → cross-file integration → compile report. Each step takes previous output; sequence fixed. |
| Dynamic adaptive decomposition — open-ended, unknown scope | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:3` + `WORKFLOW_ENFORCEMENT.md:11.2` | Starts with goal → investigate → plan evolves with discovery. Best for legacy exploration, security audits, research, unfamiliar debugging. **Advantages:** adapts to complexity. **Limits:** less predictable, harder to estimate/debug. |
| Legacy test-writing example (dynamic) | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:3` · `Exercise-2/coordinator.py:62-80` + `Exercise-3/agent.py:72-136` | Map → prioritise → execute → discover Module A depends on Module B → reprioritise (would not exist in fixed). |
| Selection framework: task → pattern | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:4` + `WORKFLOW_ENFORCEMENT.md:11.3` | Code review → fixed; legacy exploration → dynamic; document extraction → fixed; unfamiliar debugging → dynamic |
| Attention dilution — definition + symptoms | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:5` + `WORKFLOW_ENFORCEMENT.md:11.4` | Processing too many items in single pass → inconsistent depth (early detailed, later shallow; same pattern flagged in one, approved in another; obvious bugs missed). |
| Attention dilution — why it happens | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:5` · `WORKFLOW_ENFORCEMENT.md:8.3` · `POSTTOOLUSE_SUPPLEMENT.md:4.3` | Attention budget / N — early items get disproportionate attention, later skimmed. Architectural, not model/context-window. |
| Multi-pass fix: per-item + cross-item integration | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:5` + `WORKFLOW_ENFORCEMENT.md:11.4` · `Exercise-2/coordinator.py:189-224` · `Exercise-3/agent.py:211-223` + `handoff.py:109-148` | Per-item local passes (full budget per file → consistent depth) + cross-file integration pass (data flow + pattern consistency). Not model/window/prompt. |
| 14-file code review — single-pass failure | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:5` | Files 1-5 detailed, 6-9 moderate, 10-14 superficial (misses null pointer + SQLi); forEach flagged in File 3, identical in File 11 approved — attention dilution |
| 14-file — multi-pass correct | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:5` + `WORKFLOW_ENFORCEMENT.md:11.4` | 14 per-file passes + integration pass → catches bugs in 10-14 and inconsistent forEach. Structural fix, not model/prompt/window. |
| Exam trap: larger context window ≠ fix | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:6` + `WORKFLOW_ENFORCEMENT.md:11.5` | Larger window holds more tokens but still dilutes attention per item — `WORKFLOW_ENFORCEMENT.md:8.3` shared ceiling |
| Exam trap: stronger prompt ≠ fix | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:6` + `WORKFLOW_ENFORCEMENT.md:11.5` · `Exercise-3/gate.py:171-184` `ENFORCEMENT_SPECTRUM` | Better prompts improve average but don't solve allocation — probabilistic vs structural |
| Exam trap: single-pass better prompts ≡ multi-pass | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:6` + `WORKFLOW_ENFORCEMENT.md:11.5` | Cannot guarantee dedicated attention per item regardless of prompt quality |
| Exam trap: batching (5 per batch) without integration | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:6` + `WORKFLOW_ENFORCEMENT.md:11.5` · `handoff.py:143-147` + `agent.py:249-258` | Reduces within-batch dilution but misses cross-batch data flow + pattern consistency |
| Exam trap: fixed pipeline for open-ended (and vice versa) | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:4,6` + `WORKFLOW_ENFORCEMENT.md:11.3/11.5` | Match to characteristics, not sophistication |
| Practice scenario (14 files, forEach) — D correct | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:7` + `WORKFLOW_ENFORCEMENT.md:11.6` | A partial (batching without integration misses cross-file), B/C wrong (window/prompt architectural), D per-file + integration structural |
| Concept checks (5 Q&A) | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:8` | Extraction → fixed, legacy audit → dynamic, 20 docs shallow late → dilution, etc. |
| Build coach — SDK wiring (local + integration agents) | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:9` · `Exercise-2/coordinator.py:189-224` + `agents.py:26-80` | `local_agents dict per file` + `integration_agent` + `ClaudeCodeOptions(agents={...})` |

---

## Artifact Graph

```
WORKFLOW_ENFORCEMENT.md                  ← narrative + code excerpts §1-11 (now §11 task decomposition fixed vs dynamic + attention dilution)
CODE_MAP.md                              ← this file — all-exercises step→file:line (1 global table + 4 exercises + §5A decomposition)
CODE_MAPPING_POINTER.md                  ← Exercise-3 exhaustive hook tables 6b-6i (kept, companion)
Exercise-1/agent_loop.py                 ← TOOLS + calculator/web_search + loop (stop_reason + tool_result + end_turn) + MAX_ITERATIONS
Exercise-2/models.py                     ← Finding / SynthesisReport / FINDING_JSON_SCHEMA / verify_attribution()
Exercise-2/agents.py                     ← WEB_SEARCH_AGENT, DOCUMENT_ANALYSIS_AGENT, SYNTHESIS_AGENT, AGENT_REGISTRY
Exercise-2/coordinator.py                ← allowedTools gate + parallel asyncio.gather + synthesis + verification
Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md ← fixed vs dynamic + attention dilution multi-pass + 14-file example + line-by-line
Exercise-5/pipeline.py                   ← 6-step multi-pass pipeline: load 14 files + single diluted + per-file local + cross-file integration + compare (std dev) + contradictions (forEach)
Exercise-5/sample_codebase/              ← 14 .ts files (File_01.ts–File_14.ts) with repeated forEach/SQLi/null patterns + import chains
Exercise-3/tools.py                      ← TOOLS + mock DB + _process_refund_impl
Exercise-3/gate.py                       ← SessionState + gates + ENFORCEMENT_SPECTRUM (92% vs 100%)
Exercise-3/handoff.py                    ← HandoffSummary (5 fields) + examples
Exercise-3/hooks.py                      ← all hook handlers + UNIFIED_HOOKS_CONFIG + FDE Declarative Frontmatters
Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md ← **NEW** — fixed sequential pipelines (prompt chaining) vs dynamic adaptive + attention dilution multi-pass (per-file + cross-file integration) + 14-file example + exam traps + practice scenario D
Exercise-3/agent.py                      ← dispatch + 3 tests + live loop
Exercise-4/tools.py                      ← 6 tools: tool_a (epoch+numeric) / tool_b (ISO+English) / tool_c (DD/MM/YYYY+single-char) + aml_check/transfer_funds/process_refund ← YOUR PROMPT
Exercise-4/hooks.py                      ← PostToolUse (STATUS_MAP+DD_MM_YYYY_RE+updatedToolOutput) + PreToolUse (threshold $500+AML) + UNIFIED_HOOKS_CONFIG
Exercise-4/gate.py                       ← SessionState (aml_passed/is_aml_verified) + ENFORCEMENT_SPECTRUM (95% vs 100%)
Exercise-4/agent.py                      ← dispatch_tool (Pre→impl→Post+_executed proof) + 6 tests (chaos/normalisation/consistent/threshold/AML/combined) + live loop
```


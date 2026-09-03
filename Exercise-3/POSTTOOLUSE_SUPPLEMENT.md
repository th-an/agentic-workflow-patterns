# PostToolUse Hook — Advanced Patterns, Isolation & Parameter Reference (Supplement)

> **Companion to** `WORKFLOW_ENFORCEMENT.md` §6.2 and `hooks.py:111-306` · **Focus:** `PostToolUse` `updatedToolOutput` transformations for `Agent`/`Task` subagent payloads, subagent isolation principles, and mandatory vs optional parameter breakdown.

---

## 1. Core Definition

A `PostToolUse` hook intercepts and mutates tool execution results **before** they are returned to the coordinator via the `updatedToolOutput` field. When applied to the `Agent` or `Task` spawning tool, it reshapes the subagent's returned payload into the coordinator's message history. (`Exercise-3/hooks.py:181-222` `handle_post_tool_use`)

- **Receives:** `{"tool_name","tool_input","tool_output"}` — `hooks.py:213`
- **Returns:** `{"updatedToolOutput": <sanitized/reshaped>}` — replaces model-visible output before history append; `hooks.py:219`
- **Only hook that transforms coordinator view** — `SubagentStop` (`hooks.py:112-143`) can only `block` completion, not mutate output. See `WORKFLOW_ENFORCEMENT.md:6.2`

---

## 2. All Core Use Cases for `PostToolUse` Hooks

| # | Use Case | What the hook does | Why it matters | Pointer |
|---|----------|--------------------|----------------|---------|
| 1 | **Metadata & Citation Structuring** | Enforces structured provenance fields (`source_url`, `page_number`, `title`, `access_date`) on raw subagent returns | Prevents downstream synthesis attribution failures — raw concatenation strips provenance, causing hallucinated/unsourced claims | `hooks.py:195-196` · `Exercise-2/models.py` `Finding` · `Exercise-2/TEST_LOGS.md:118-126` (8 errors when stripped) |
| 2 | **Context Window Optimization & Summarization** | Truncates, summarizes, or prunes verbose raw payloads before they clutter the coordinator's limited token budget | Avoids `model_context_window_exceeded` and exponential token cost when document subagents ingest multi-MB payloads | `hooks.py:197-198` |
| 3 | **Sensitive Data Scrubbing & Compliance (PII/HIPAA)** | Sanitizes raw DB/search/API results by masking PII and credentials programmatically | Deterministic GDPR/HIPAA enforcement at runtime — no reliance on model self-censorship | `hooks.py:199-200` `PII_PATTERNS` |
| 4 | **Schema Normalization** | Transforms unstructured text or varying subagent `dict` shapes into a strict, unified JSON schema expected by the coordinator | Guarantees `HandoffSummary` (`handoff.py:25-34`) / `SynthesisReport` (`Exercise-2/models.py`) validators pass | `hooks.py:201-202` |
| 5 | **Telemetry & Error Extraction** | Parses raw execution outputs to inject performance metrics, latency, or clean error codes directly into the coordinator's view | Exposes operational signal without changing core model prompts — coordinator can branch on `error_code` vs raw stack trace | `hooks.py:203-204` |

---

## 3. Six Detailed Real-World Use Cases (3 Core + 3 Additional)

### 3.1 Preserving Structured Metadata for Research Synthesis

*The Problem:* A `web_search_subagent` (`Exercise-2/agents.py:WEB_SEARCH_AGENT`) returns rich text with page URLs, but raw concatenation strips provenance fields (`source_url`, `document_name`, `page_number` at `Exercise-2/models.py`). Downstream synthesis agents (`SYNTHESIS_AGENT`) then hallucinate unsourced claims — reproduced as 8 attribution errors when metadata was stripped.

*Hook Mechanism:* When the coordinator's `Task`/`Agent` tool finishes, the `PostToolUse` hook intercepts the subagent's raw return `dict` and wraps both `findings` and citation metadata (`source_url`, `title`, `access_date`) into a strict structured envelope before returning `updatedToolOutput`. See `hooks.py:215-219` and minimal impl below:

```python
def handle_post_tool_use(payload):
    if payload["tool_name"] in ("Agent", "Task"):
        raw = payload.get("tool_output") or {}
        if isinstance(raw, dict) and "findings" in raw:
            for f in raw["findings"]:
                f.setdefault("source_url", "[MISSING: injected by PostToolUse]")
                f.setdefault("page_number", None)
            return {"updatedToolOutput": json.dumps(raw)}
    return {}
```

*Outcome:* Coordinator history contains explicit metadata for every finding, preventing attribution errors during multi-source aggregation — `Exercise-2/coordinator.py` passes complete `Finding` JSON to synthesis.

### 3.2 Context Window Pruning on Deep Document Ingestion

*The Problem:* A `document_analysis_subagent` reads multi-megabyte PDFs/log dumps. Passing full raw `tool_output` back triggers `model_context_window_exceeded` or drives token costs exponentially.

*Hook Mechanism:* The `PostToolUse` hook extracts top semantic highlights and key numeric tables, discards boilerplate/binary headers using `updatedToolOutput` (`hooks.py:111-126` pattern):

```python
summarized = extract_highlights(tool_output)  # semantic extract
return {"updatedToolOutput": summarized}
```

*Outcome:* Information-dense summary (e.g., 50,000 → 1,500 tokens), preserving context space for orchestration. Mirrors `Exercise-3/agent.py:211-225` parallel gather latency = `max`, not `sum`.

### 3.3 Programmatic PII & Credential Redaction in Enterprise Databases

*The Problem:* A DB subagent querying production PostgreSQL inadvertently extracts SSNs, credit card tokens, auth secrets alongside valid records.

*Hook Mechanism:* Deterministic regex interceptor executes over `tool_output` string, masking sensitive substrings before coordinator processes payload (`hooks.py:150-174` `PII_PATTERNS`):

```python
import re
PII_PATTERNS = [
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4}\b"), "[REDACTED_CARD]"),
    (re.compile(r"sk-[a-zA-Z0-9]{20,}"), "[REDACTED_SECRET]"),
]
def handle_post_tool_use(payload):
    if payload["tool_name"] in ("Agent","Task","get_customer","lookup_order"):
        sanitized = str(payload.get("tool_output") or "")
        for pat, repl in PII_PATTERNS:
            sanitized = pat.sub(repl, sanitized)
        return {"updatedToolOutput": sanitized}
    return {}
```

*Outcome:* Deterministic GDPR/HIPAA compliance before data enters conversation history — fires in `agent.py:50-64` after every tool.

### 3.4 Enterprise Database & API Error Masking (Preventing Security Leakage)

*The Scenario:* A SQL executor or internal REST API tool encounters a DB failure/stack trace (e.g., exposing internal IP addresses, table schema definitions, SQL syntax errors). Raw traces would leak infrastructure details downstream.

*Hook Mechanism:* A `PostToolUse` hook intercepts the raw DB error payload **before** it reaches the coordinator's message history (`hooks.py:181-222` `handle_post_tool_use`):

```python
def handle_post_tool_use(payload):
    output = str(payload.get("tool_output") or "")
    if "Traceback" in output or "psycopg2" in output or "SQL syntax" in output:
        return {"updatedToolOutput": json.dumps({
            "status": "query_failed",
            "error_code": "INVALID_FILTER",
            "message": "Query failed — see error_code. No infrastructure details exposed."
        })}
    return {}
```

*Real-World Application:* Replaces raw stack traces/infrastructure details with sanitized, standardized error objects (e.g., `{"status":"query_failed","error_code":"INVALID_FILTER"}`) using `updatedToolOutput`. Prevents coordinator LLM from getting confused by noisy tracebacks or leaking details downstream. Contrasts with telemetry case below — this is **redaction**, not enrichment.

### 3.5 Multi-Agent Cost & Telemetry Aggregation

*The Scenario:* A coordinator spawns multiple subagents in parallel (`asyncio.gather` at `Exercise-3/agent.py:211-223` / `Exercise-2/coordinator.py` parallel research), but operations requires end-to-end token attribution and latency tracking without altering prompt payloads.

*Hook Mechanism:* When `Task`/`Agent` spawning finishes, the `PostToolUse` hook extracts subagent execution runtime, token consumption, and model version from `tool_output` metadata (`hooks.py:181-222`):

```python
def handle_post_tool_use(payload):
    if payload["tool_name"] in ("Agent","Task"):
        meta = payload.get("tool_output", {}).get("_telemetry", {})
        # log to Datadog/Prometheus without prompt change
        log_telemetry(subagent_type=payload["tool_input"].get("subagent_type"),
                      tokens=meta.get("tokens"), latency_ms=meta.get("latency_ms"),
                      model=meta.get("model"))
        # inject footer into coordinator view
        return {"updatedToolOutput": payload["tool_output"]["content"] +
                f"\n\n[telemetry: tokens={meta.get('tokens')} latency={meta.get('latency_ms')}ms]"}
    return {}
```

*Real-World Application:* Hook logs metrics directly to internal telemetry (Datadog, Prometheus) and injects an execution metadata footer into `updatedToolOutput`. Central orchestrator monitors token budget programmatically while maintaining clean conversational context — complementary to `SubagentStart` OTel/budget injection at `hooks.py:46-55` / `WORKFLOW_ENFORCEMENT.md:6.3`.

### 3.6 Standardizing Heterogeneous Spoke Output Formats

*The Scenario:* Different subagents or third-party tools return varying output shapes (one returns CSV strings, another unstructured markdown, a third nested JSON). Coordinator aggregation would fail on shape mismatch.

*Hook Mechanism:* A `PostToolUse` hook acts as a deterministic schema normalization layer directly on `tool_output` (`hooks.py:181-222`):

```python
def handle_post_tool_use(payload):
    if payload["tool_name"] in ("Agent","Task"):
        raw = payload.get("tool_output")
        normalized = normalize_to_schema(raw)  # CSV/markdown/JSON → {"content":...,"metadata":{...}}
        # Ensure unified JSON with content+metadata + agent_name/timestamp/subtopic
        normalized.setdefault("metadata", {}).update({
            "agent_name": payload["tool_input"].get("subagent_type"),
            "timestamp": iso_now(),
        })
        return {"updatedToolOutput": json.dumps(normalized)}
    return {}
```

*Real-World Application:* Parses varied outputs into a uniform JSON schema with explicitly separated `content` and `metadata` dicts (including `agent_name`, `timestamp`, `subtopic`) before appending to coordinator's message history. Prevents parsing failures when coordinator aggregates findings across diverse worker tools — same principle as `Finding` (`Exercise-2/models.py`) and `HandoffSummary` (`handoff.py:25-34`) envelopes.

---

## 4. Why PostToolUse Is Necessary — Subagent Isolation & Hub-and-Spoke

### 4.1 Aren't all subagents isolated?

**Yes.** Subagents are stateless functions that execute independent API calls with no shared memory, global variables, or inter-agent communication channels (`WORKFLOW_ENFORCEMENT.md:6.3`).

**Contextually isolated:** A subagent does not inherit coordinator chat history, system instructions, or prior subagent outputs unless explicitly passed in its prompt payload (`Exercise-2/coordinator.py` complete `Finding` JSON pass-through).

**Hub-and-spoke:** All communication flows exclusively through the hub (coordinator) and never laterally between spokes (subagents). (`Exercise-3/agent.py:175-278` multi-concern decomposition)

### 4.2 The technical value — why hook injection is necessary

Because subagents have **zero default access** to outside context, they cannot natively know about runtime environment state (remaining session token budgets) or external infrastructure (Redis cache holding pre-parsed documents).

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

*The Problem:* If Subagent B needs data that Subagent A already fetched and cached in Redis, Subagent B cannot ask Subagent A directly (violating hub-and-spoke), nor can it guess where cached data lives (due to contextual isolation).

*The Solution via `SubagentStart`:* The hook programmatically injects the cache pointer (e.g., `cache_key: "doc_summary_123"`) and execution parameters (e.g., `budget_remaining: 1200_tokens`) directly into the subagent's initial `additionalContext` at spawn time (`hooks.py:46-55` `handle_subagent_start` → `{"additionalContext": "..."}`).

*The Result:* Subagent receives exact infrastructure pointer in its isolated prompt — without direct agent-to-agent chatter, without leaky globals, without violating hub-and-spoke.

### 4.3 Is the subagent not aware of its remaining tokens?

**No, the subagent is not aware.**

- **No Global or Session Scope:** Claude only knows what exists inside its immediate input message array and its configured `max_tokens` limit. No access to session metadata, external billing balances, or cumulative tokens prior agents consumed (`gate.py:27-46` `SessionState` is coordinator-owned).
- **Stateless API Invocations:** Every subagent call is a fresh, isolated API request with no shared memory or inherited history (`Exercise-1/agent_loop.py:79-84` `client.messages.create`).
- **The "Shared Ceiling" Problem:** If enterprise task has total budget ceiling of 10,000 tokens and upstream agents already consumed 8,800, the subagent cannot calculate this. Uninformed, it will generate 2,000-word response breaching global threshold. Ingesting `budget_remaining: 1200_tokens` via `additionalContext` (`hooks.py:54` pattern) informs reasoning so it adaptively condenses output.

### 4.4 Why execution parameters are needed for "already collected data"

Even when data is already fetched/cached (e.g., Redis), downstream subagent needs runtime parameters to determine **how to process** it:

- **Access Pointers vs. Context Bloat:** Raw data cannot be directly accessed across subagents. Providing `cache_key: "doc_summary_123"` allows retrieval via tool instead of packing hundreds of thousands of raw tokens into prompt (`WORKFLOW_ENFORCEMENT.md:6.3` Budget/Cache injection).
- **Dynamic Chunk & Scope Partitioning:** Coordinator must define non-overlapping bounds. Params tell subagent *which slice* to process (e.g., `start_page:50`, `end_page:100`, `focus_fields:["financial_metrics"]`) so it avoids re-analyzing parts handled elsewhere (`Exercise-3/agent.py:194-201` concern decomposition).
- **Output Concurrency & Format Targets:** Collected data is raw. Params provide target constraints — schema format, extraction depth, character limits — ensuring output matches downstream synthesis expectations (`Exercise-2/models.py` `Finding` envelope).

*Example — passing execution boundaries via `SubagentStart` alongside tool params:*

```python
def handle_subagent_start(payload):
    # Business: tenant compliance + tier routing; Technical: budget/cache/OTel/sandbox
    budget = redis.get("session:token_budget")  # e.g., 8500 remaining
    cache_key = f"findings:{payload['subagent_id']}"
    return {"additionalContext": (
        f"budget_remaining={budget} cache_key={cache_key} "
        f"start_page=50 end_page=100 focus_fields=[financial_metrics]"
    )}
```

See `WORKFLOW_ENFORCEMENT.md:6.3` for full 6 injection patterns.

---

## 5. Mandatory vs Optional Execution Parameters

### 5.1 Subagent Configuration & Tool Calling (`AgentDefinition` / Tool Gate)

When defining and executing subagents via the coordinator:

**Mandatory:**

- **`allowedTools` containing `"Task"` (or `"Agent"`)**: Binary, non-negotiable tool permission gate. Without it, coordinator physically cannot spawn subagents. (`Exercise-2/README.md:Step1` · `Exercise-2/coordinator.py:allowed_tools=["Read","Task","Agent"]` · `Exercise-1/agent_loop.py:79-84` `tools=` param)
- **`AgentDefinition` Parameters** (every subagent requires all three):
  1. **Description**: Coordinator LLM uses it to decide when to invoke the worker (`Exercise-2/agents.py:WEB_SEARCH_AGENT`).
  2. **System Prompt**: Behavioral instructions/persona under which subagent runs (`Exercise-2/agents.py` `prompt=`).
  3. **Tool Restrictions**: Scoped permissions specifying which tools the subagent can execute (`Exercise-2/agents.py` `tools=["WebSearch","WebFetch"]` vs `tools=["Read","Grep","Glob"]` vs `tools=[]`).
- **Assigned Subtopic / Task Objective (in Prompt)**: Must be injected dynamically because subagents have isolated context and zero inherited state (`Exercise-3/agent.py:194-201` concern decomposition prompt injection).

**Optional / Context-Dependent:**

- **`context_instructions`**: Operational guidelines/background rules passed alongside subtopic — only when subagent requires task-specific constraints.
- **Raw Collected Data (`raw_data`)**: Forwarded intermediate results (e.g., search findings into analysis agent). Mandatory *only* when downstream depends on prior outputs; not required for first-stage/standalone subagents (`Exercise-2/coordinator.py` synthesis prompt needs full `Finding` array).
- **Structured Provenance Metadata (`source_url`, `title`, `page_number`)**: Optional for internal execution, but mandatory when downstream requires citation/attribution (`Exercise-2/models.py` `Finding` → `SynthesisReport.verify_attribution()`).

### 5.2 Messages API Call Parameters (`client.messages.create`)

As shown in `Exercise-1/agent_loop.py:79-84`:

**Mandatory:**

- **`model`**: Model identifier string (e.g., `MODEL_NAME` `claude-haiku-4-5-20251001`) — `agent_loop.py:80`.
- **`max_tokens`**: Upper generation ceiling to prevent over-generation/runaway costs — `agent_loop.py:81`.
- **`messages`**: Conversational turn array with at least user role/content (`[{"role":"user","content":user_prompt}]`) — `agent_loop.py:82`.

**Optional:**

- **`system`**: Top-level persona/instruction string. API accepts message arrays without distinct `system` arg, but standard for persona setting.
- **`tool_choice`**: Controls tool selection mode (defaults to auto; setting to `'any'` is anti-pattern — prevents normal `end_turn` termination).

### 5.3 Loop Control Parameters

**Mandatory for Primary Control:**

- **`stop_reason` Inspection**: Only authoritative mandatory signal for agentic loop control (`"tool_use"` → continue executing tools, `"end_turn"` → terminate) — `agent_loop.py:89-113` `if response.stop_reason == "tool_use":` / `elif == "end_turn":`.

**Optional (Secondary Safeguard):**

- **`max_refinement_iterations` / Iteration Caps**: Secondary safety net against infinite/runaway loops (`agent_loop.py:63` `MAX_ITERATIONS=20`). Must **never** be used as primary termination — `agent_loop.py:123-124` warning if cap triggers.

### Summary Reference Table

| Execution Parameter | Level | Purpose / Role |
|---|---|---|
| **`allowedTools: ["Task" / "Agent"]`** | **Mandatory** | Binary gate allowing coordinator to spawn subagents |
| **`AgentDefinition` (Desc, System Prompt, Tools)** | **Mandatory** | Enables dynamic selection and scoping |
| **`model`, `max_tokens`, `messages`** | **Mandatory** | Core API payload for message turn |
| **`stop_reason` check** | **Mandatory** | Authoritative primary loop control |
| **`system` (in API call)** | **Optional** | Role/persona constraints |
| **`context_instructions` / `raw_data`** | **Optional** | Injected only when subagent needs task-specific context or prior findings |
| **Structured Metadata (`source_url`, etc.)** | **Optional** | Required only if downstream synthesis mandates attribution |
| **Iteration Cap (`max_refinement_iterations`)** | **Optional** | Secondary fallback against runaway execution |

---

## 6. How to Implement — Minimal Code Snippets

### PostToolUse — metadata envelope (Exercise-2 Finding)

```python
# WORKFLOW_ENFORCEMENT.md:6.2 — hooks.py:405-419
def handle_post_tool_use(payload):
    if payload["tool_name"] in ("Agent", "Task"):
        raw = payload.get("tool_output") or {}
        if isinstance(raw, dict) and "findings" in raw:
            for f in raw["findings"]:
                f.setdefault("source_url", "[MISSING: injected by PostToolUse]")
                f.setdefault("page_number", None)
            return {"updatedToolOutput": json.dumps(raw)}
        sanitized = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "***-**-****", str(raw))
        return {"updatedToolOutput": sanitized}
    return {}
```

### SubagentStart — additionalContext injection (budget + cache + OTel)

```python
# hooks.py:46-55 · WORKFLOW_ENFORCEMENT.md:6.3
def handle_subagent_start(payload):
    print(f"[Hook:SubagentStart] subagent_type={payload.get('subagent_type')} id={payload.get('subagent_id')}")
    # return {"additionalContext": "Customer is premium tier — prioritize refund."}
    # or: traceparent / sandbox endpoint / budget_remaining + cache_key
    return {}  # observe-only
```

### SubagentStop — handoff validation (block completion)

```python
# hooks.py:58-79
def handle_subagent_stop(payload):
    data = payload.get("output") or {}
    if isinstance(data, dict) and "customer_id" in data:
        if not data.get("customer_id") or not data.get("recommended_action"):
            return {"decision": "block", "reason": "Handoff missing required fields — complete all 5 fields before finishing."}
    return {"decision": "allow"}
```

### PreToolUse — financial + spawning gate (deterministic 0% failure)

```python
# gate.py:145-165 + hooks.py:82-108
def handle_pre_tool_use(payload):
    if payload["tool_name"] in ("Agent","Task"):
        if not is_authorized(payload["tool_input"].get("subagent_type")):
            return {"decision": "block", "reason": "Unauthorized delegation."}
    if payload["tool_name"] == "process_refund":
        from gate import pre_tool_use_gate_hook
        return pre_tool_use_gate_hook(payload["tool_name"], payload["tool_input"])
    return {"decision": "allow"}
```

---

## 7. Pointers — Where to Find Each Concept

| Concept | Pointer | Note |
|---|---|---|
| PostToolUse definition + 5 core uses | `WORKFLOW_ENFORCEMENT.md:6.2` · `hooks.py:181-222` | `updatedToolOutput` before history |
| 3 detailed use cases (metadata, pruning, PII) | `WORKFLOW_ENFORCEMENT.md:6.2` · `hooks.py:150-174` | Problem→Hook→Outcome |
| 3 additional use cases (error masking, telemetry, hetero normalization) | This doc §3.4-3.6 · `hooks.py:181-222` | Error masking vs telemetry vs schema |
| Subagent isolation & hub-and-spoke | This doc §4 · `WORKFLOW_ENFORCEMENT.md:6.3` | Redis cache + budget injection |
| Mandatory vs optional params | This doc §5 · `Exercise-2/agents.py` · `Exercise-1/agent_loop.py:79-84` | AgentDefinition + Messages API + loop control |
| SubagentStart injection | `hooks.py:46-55` · `WORKFLOW_ENFORCEMENT.md:6.3` | `additionalContext` |
| Handoff validation (SubagentStop) | `hooks.py:58-79` · `handoff.py:36-55` `is_complete()` | `decision:block` |
| Bypass test (8%→0% proof) | `Exercise-3/agent.py:72-136` | Deterministic gate |

---

*Generated as supplement to `WORKFLOW_ENFORCEMENT.md` (589 lines) and `CODE_MAPPING_POINTER.md` (212 lines). Run `python Exercise-3/agent.py` (mocked) or `python Exercise-2/coordinator.py` (mocked) to verify hooks and attribution.*

# Subagent-Scoped PreToolUse & PostToolUse Hooks — Least-Privilege RBAC (Supplement)

> **Companion to** `WORKFLOW_ENFORCEMENT.md` §6.5 + `hooks.py:441-476` + `FDE_PERSPECTIVE.md:5`
> **Focus:** Deterministic policies and output transformations that apply **exclusively** to specific worker agents via `AgentDefinition(hooks=...)` — blanket coordinator hooks would pollute unprivileged personas.

---

## 1. Core Definition

Subagent-scoped `PreToolUse` and `PostToolUse` hooks are registered **inside** an `AgentDefinition` frontmatter and fire **only** for that worker's tool calls — not for the coordinator or other subagents. This aligns with **least-privilege scoping** and programmatic enforcement for high-risk operations.

- **Scope:** `AgentDefinition(hooks={"PreToolUse": [...], "PostToolUse": [...]})` — `hooks.py:441-476` `SUBAGENT_HOOKS_EXAMPLE`
- **Registration (SDK dictionary):**

```python
ClaudeCodeOptions(
    hooks={...},  # coordinator-level (global)
    agents={
        "procurement_subagent": AgentDefinition(
            description="Handles PO creation",
            prompt="You handle procurement...",
            tools=["query_catalog", "create_purchase_order"],
            hooks={  # ← fires ONLY for this worker
                "PreToolUse": [{"matcher": "create_purchase_order",
                                "hooks": [{"type": "command", "command": "python hooks/procurement_cap.py"}]}],
                "PostToolUse": [{"matcher": "query_employee_db",
                                 "hooks": [{"type": "command", "command": "python hooks/hr_redaction.py"}]}]
            }
        )
    }
)
```

- **Receives/Returns:** Same as coordinator hooks — `PreToolUse: {"decision":"block","reason":...}` ; `PostToolUse: {"updatedToolOutput":...}` — but scoped.
- **Why not coordinator hooks?** Coordinator `PreToolUse` on `process_refund` would gate **all** refund attempts identically; subagent-scoped hooks let `procurement_subagent` enforce `$500` while `customer_support_subagent` enforces `$25` courtesy credit independently (`hooks.py:441-476`).

---

## 2. Scoped vs Global — When to Use Which

| Need | Correct scope | Why |
|------|--------------|-----|
| Per-persona spending cap (procurement $500 vs support $25) | Subagent-scoped `PreToolUse` | Different thresholds per role — global hook cannot distinguish persona |
| Clause-specific redline blocking (NDA indemnification) | Subagent-scoped `PreToolUse` on `Edit` | Only NDA reviewer needs that predicate; general drafting should not be blocked |
| Salary/SSN field stripping vs entitlement | Subagent-scoped `PostToolUse` | HR benefits needs gated salary fields; IT directory must strip payroll entirely |
| SQL SELECT-only vs migration DDL | Subagent-scoped `PreToolUse` on `execute_sql` | Reporting is read-only; migration is authorized to mutate — opposite policies |
| Log compression for verbose tools only | Subagent-scoped `PostToolUse` | Log analyzer returns MB traces; status checker returns tiny JSON — asymmetric |
| Sandbox token injection for untrusted code | Subagent-scoped `PreToolUse` on `bash_execute` | Only code evaluator needs container isolation; docs indexer runs locally |
| Global refund prerequisite (verified customer) | Coordinator `PreToolUse` | Universal invariant — every refund path needs verification (`gate.py:65-95`) |
| Spawning quota (tenant tier) | Coordinator `PreToolUse` on `Agent/Task` | Global concurrency limit — not per-subagent |

---

## 3. Six Real-World Use Cases (3 Business + 3 Technical)

### 3.1 Business 1 — Tiered Financial Spending Caps (Procurement vs Tier-1 Support)

*The Scenario:* Enterprise operations hub — `procurement_subagent` purchases software licenses/hardware via internal ordering tool; `customer_support_subagent` processes low-dollar courtesy credits. Same `create_purchase_order` / `process_refund` surface, different authorization thresholds.

*Hook Mechanism:* Subagent-scoped `PreToolUse` mounted **strictly to** `procurement_subagent`:

```python
# hooks/procurement_cap.py — scoped to procurement_subagent
def handle_pre_tool_use(payload):
    if payload["tool_name"] == "create_purchase_order":
        amount = payload["tool_input"].get("amount", 0)
        if amount > 500:
            return {"decision": "block",
                    "reason": "Procurement PO $500+ requires manager approval — escalated to ServiceNow."}
    return {"decision": "allow"}
```

Support subagent runs without procurement permissions or under independent `$25` courtesy credit gate. No cross-pollution.

*Business Value:* Prevents rogue spending, enforces deterministic corporate delegation-of-authority without burdening unprivileged subagents with irrelevant checks. Mirrors `hooks.py:138-164` billing cap pattern (`billing_cap.py: if amount > 500 → block`).

---

### 3.2 Business 2 — Legal Contract Redlining vs General Drafting Permissions

*The Scenario:* Legal orchestrator coordinates `nda_review_subagent` (standardized boilerplate redlines) and `external_counsel_subagent` (broader drafting). High-risk indemnification clauses must not be altered autonomously.

*Hook Mechanism:* Subagent-scoped `PreToolUse` attached to NDA reviewer — blocks `Edit`/`Write` if target clause matches non-standard liability terms:

```python
# hooks/nda_redline_gate.py — scoped to nda_review_subagent
NON_STANDARD = ("indemnif", "hold harmless", "unlimited liability")
def handle_pre_tool_use(payload):
    if payload["tool_name"] in ("Edit", "Write"):
        content = str(payload["tool_input"].get("content") or payload["tool_input"].get("file_text") or "")
        if any(t in content.lower() for t in NON_STANDARD) and "boilerplate" not in content.lower():
            return {"decision": "block",
                    "reason": "High-risk indemnification clause — non-standard liability terms require partner review."}
    return {"decision": "allow"}
```

Standard clause edits pass through smoothly; external counsel subagent (broader authority) has no such gate or a different scoped policy.

*Business Value:* Eliminates organizational legal risk by enforcing strict programmatic boundary lines on junior/automated review workflows while permitting autonomous drafting for routine agreements.

---

### 3.3 Business 3 — Role-Based Data Access (HR Compensation vs General Directory Search)

*The Scenario:* Internal enterprise assistant coordinates `hr_benefits_subagent` (looks up compensation packages) and `it_directory_subagent` (looks up office desk locations). Both call `query_employee_db` / `get_customer`.

*Hook Mechanism:* Both subagents call the same tool, but with **different scoped `PostToolUse` hooks**:

```python
# hr_benefits_subagent — scoped PostToolUse: entitlement-gated salary passthrough
def handle_post_tool_use(payload):
    if payload["tool_name"] == "query_employee_db":
        raw = payload.get("tool_output") or {}
        if not has_entitlement(payload, "salary:read"):
            raw = {k: v for k, v in raw.items() if k not in ("salary", "ssn", "compensation")}
            raw["salary"] = "[REDACTED: entitlement required]"
        return {"updatedToolOutput": json.dumps(raw)}
    return {}

# it_directory_subagent — scoped PostToolUse: strip payroll/SSN entirely
def handle_post_tool_use(payload):
    if payload["tool_name"] == "query_employee_db":
        raw = payload.get("tool_output") or {}
        stripped = {k: v for k, v in raw.items() if k not in ("salary", "ssn", "payroll", "compensation")}
        return {"updatedToolOutput": json.dumps(stripped)}
    return {}
```

*Business Value:* Guarantees regulatory compliance (GDPR, internal payroll privacy) via field-level access control at the tool perimeter per agent persona — same `PII_PATTERNS` principle at `hooks.py:320-325`, scoped asymmetrically.

---

### 3.4 Technical 1 — Scoped SQL Mutation Interception (Read-Only Analytics vs Migration Agent)

*The Scenario:* DB admin coordinator delegates to `reporting_subagent` (analytical `SELECT` only) and `migration_subagent` (authorized `DDL`/`DML`). Both have `execute_sql` access.

*Hook Mechanism:* Subagent-scoped `PreToolUse` on `reporting_subagent` parses SQL AST before execution; `migration_subagent` gets a different scoped gate:

```python
# reporting_subagent — scoped PreToolUse: read-only guard
FORBIDDEN = ("drop ", "alter ", "update ", "delete ", "truncate ", "grant ")
def handle_pre_tool_use(payload):
    if payload["tool_name"] == "execute_sql":
        sql = str(payload["tool_input"].get("query") or payload["tool_input"].get("sql") or "").lower()
        if any(kw in sql for kw in FORBIDDEN):
            return {"decision": "block",
                    "reason": "Reporting subagent is read-only — DDL/DML blocked (DROP/ALTER/UPDATE/DELETE)."}
    return {"decision": "allow"}

# migration_subagent — scoped PreToolUse: timeout + transaction guard (FDE wiring)
def handle_pre_tool_use(payload):
    if payload["tool_name"] == "execute_sql":
        payload["tool_input"].setdefault("lock_timeout_ms", 5000)
        payload["tool_input"].setdefault("rollback_on_error", True)
    return {"decision": "allow"}
```

*Technical Value:* Least-privilege security at the execution boundary — prompt injection/hallucination in reporting subagent cannot alter production tables, while migration retains authorized mutation semantics.

---

### 3.5 Technical 2 — Asymmetric Payload Compression (Log Parsing vs Fast Search)

*The Scenario:* DevOps incident-triage coordinator deploys `log_analyzer_subagent` (queries raw container output from CloudWatch/Datadog) and `status_checker_subagent` (health ping endpoints).

*Hook Mechanism:* `log_analyzer_subagent` possesses a scoped `PostToolUse` that compresses MB-sized stack trace arrays into a dense 10-line error distribution report via `updatedToolOutput`; status checker bypasses compression:

```python
# log_analyzer_subagent — scoped PostToolUse: deduplicate + compress
def handle_post_tool_use(payload):
    if payload["tool_name"] == "query_logs":
        raw = str(payload.get("tool_output") or "")
        if len(raw) > 5000:
            dist = Counter(extract_error_lines(raw))  # dedupe
            summary = "\n".join(f"{k}: {v}" for k, v in dist.most_common(10))
            footer = f"\n[compressed {len(raw)}→{len(summary)} chars; deduped {len(dist)} unique errors]"
            return {"updatedToolOutput": summary + footer}
    return {}
# status_checker_subagent — no PostToolUse compression (tiny JSON passthrough)
```

*Technical Value:* Prevents context window exhaustion (`model_context_window_exceeded`) from verbose infrastructure logs without imposing deserialization latency on lightweight tools. Same pruning principle as `hooks.py:430-435` (50k→1.5k) but scoped per-spoke.

---

### 3.6 Technical 3 — Ephemeral Sandbox Token Injection for Code Execution

*The Scenario:* Development coordinator delegates to `untrusted_code_evaluator` (runs code in ephemeral isolated Docker) and `documentation_indexer` (local disk tools).

*Hook Mechanism:* Scoped `PreToolUse` on `untrusted_code_evaluator` intercepts `bash_execute`, provisions a fresh container sandbox with network isolation, injects short-lived auth tokens:

```python
# untrusted_code_evaluator — scoped PreToolUse: sandbox provision + token injection
def handle_pre_tool_use(payload):
    if payload["tool_name"] in ("bash_execute", "Bash", "execute_code"):
        sandbox = provision_sandbox(network_isolated=True, ttl_s=600)  # ephemeral Docker
        payload["tool_input"]["sandbox_endpoint"] = sandbox["endpoint"]
        payload["tool_input"]["auth_token"] = sandbox["token"]  # short-lived
        payload["tool_input"]["network"] = "isolated"
        print(f"[scoped PreToolUse] provisioned sandbox {sandbox['endpoint']}")
    return {"decision": "allow"}  # allow with injected fields (or rewrite)
# documentation_indexer — no sandbox wiring; executes on local Read/Grep/Glob
```

*Technical Value:* Decouples infrastructure provisioning from agent reasoning — container sandboxing applies only where execution risk exists, avoiding virtualization overhead on safe spokes. Complements `SubagentStart` ephemeral sandbox (`WORKFLOW_ENFORCEMENT.md:6.3` Technical 2) — `PreToolUse` injects per-call tokens, `SubagentStart` provisions the environment at birth.

---

## 4. FDE Integration — Least-Privilege RBAC Matrix

| Persona A (scoped hook) | Persona B (different/no hook) | Hook type | File |
|--------------------------|-------------------------------|-----------|------|
| `procurement_subagent` — `$500` PO cap | `customer_support_subagent` — `$25` credit gate | Scoped `PreToolUse` on `create_purchase_order` | §3.1 |
| `nda_review_subagent` — blocks indemnification edits | `external_counsel_subagent` — broader drafting | Scoped `PreToolUse` on `Edit` | §3.2 |
| `hr_benefits_subagent` — entitlement-gated salary | `it_directory_subagent` — strips payroll/SSN | Scoped `PostToolUse` on `query_employee_db` | §3.3 |
| `reporting_subagent` — blocks DDL/DML (AST) | `migration_subagent` — lock timeout + rollback | Scoped `PreToolUse` on `execute_sql` | §3.4 |
| `log_analyzer_subagent` — compresses MB traces | `status_checker_subagent` — passthrough | Scoped `PostToolUse` | §3.5 |
| `untrusted_code_evaluator` — sandbox token injection | `documentation_indexer` — local disk | Scoped `PreToolUse` on `bash_execute` | §3.6 |

Additional FDE enterprise-wide patterns (§5): identity access vs general helpdesk (credential-reset gate), web-crawling vs air-gapped internal analysis (egress controls), tenant spawning quota vs per-spoke caps — see `FDE_PERSPECTIVE.md:5`.

---

## 5. Hook vs Hook — Scoped vs Global vs Lifecycle

| Need | Correct hook | Why not the other |
|------|-------------|-------------------|
| Per-persona policy (different caps, different PII rules) | **Subagent-scoped** `Pre/PostToolUse` in `AgentDefinition` | Coordinator hook applies blanket rule — violates least-privilege |
| Universal invariant (refund requires verification) | Coordinator `PreToolUse` | Must gate every path — scoping would leave gaps |
| Block subagent spawning (quota, unauthorized delegation) | Coordinator `PreToolUse` on `Agent`/`Task` | `SubagentStart` cannot block (observational only) |
| Transform coordinator view of subagent return | `PostToolUse` on `Agent`/`Task` with `updatedToolOutput` | `SubagentStop` cannot mutate output |
| Inject trace/context/cache at subagent birth | `SubagentStart` with `additionalContext` | `PreToolUse` blocks; `PostToolUse` fires after |
| Gate subagent completion (schema, disclosure, tests) | `SubagentStop` with `decision:block+reason` | `PostToolUse` cannot block completion |

---

## 6. Pointers — Where to Find Each Concept

| Concept | Code Pointer | Doc Pointer |
|---------|-------------|-------------|
| Subagent-scoped definition | `hooks.py:441-476` `SUBAGENT_HOOKS_EXAMPLE` | This doc §1 |
| Tiered spending caps ($500 vs $25) | `hooks.py:441-476` `billing_agent` vs `support_agent` | This doc §3.1, `WORKFLOW_ENFORCEMENT.md:6.5`, `FDE_PERSPECTIVE.md:5.1` |
| Legal contract redlining gate | `hooks.py` NDA `PreToolUse` on `Edit` | This doc §3.2 |
| HR compensation vs directory (PII) | `hooks.py:320-325` `PII_PATTERNS` + scoped `PostToolUse` | This doc §3.3, `FDE_PERSPECTIVE.md:5.1` |
| SQL read-only vs migration | `hooks.py` scoped `execute_sql` matcher | This doc §3.4, `FDE_PERSPECTIVE.md:1.3` |
| Log compression (asymmetric) | `hooks.py:430-435` pruning + scoped `query_logs` | This doc §3.5, `POSTTOOLUSE_SUPPLEMENT.md:3.2` |
| Sandbox token injection | `hooks.py:84-118` sandbox + scoped `bash_execute` | This doc §3.6, `WORKFLOW_ENFORCEMENT.md:6.3` |
| SDK registration syntax | `hooks.py:199-211` `UNIFIED_HOOKS_CONFIG` | This doc §1, `WORKFLOW_ENFORCEMENT.md:6` |
| Least-privilege matrix | `hooks.py:441-476` + this doc §4 | `FDE_PERSPECTIVE.md:5.3` |

---

*Generated as supplement to `WORKFLOW_ENFORCEMENT.md` §6.5 and `FDE_PERSPECTIVE.md` §5. Run `python Exercise-3/agent.py` (mocked) — TEST 1 gate + TEST 3 multi-concern demonstrate global vs scoped enforcement. Pair with `POSTTOOLUSE_SUPPLEMENT.md` (transforms) + `SUBAGENTSTOP_SUPPLEMENT.md` (completion gates) for full matrix.*

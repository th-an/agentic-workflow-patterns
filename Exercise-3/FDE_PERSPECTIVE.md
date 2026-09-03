# Forward Deployed Engineer (FDE) Perspective — SDK Hooks as Enterprise Integration Points

> **Companion to** `WORKFLOW_ENFORCEMENT.md` + `POSTTOOLUSE_SUPPLEMENT.md` + `SUBAGENTSTOP_SUPPLEMENT.md` + `SUBAGENT_SCOPED_SUPPLEMENT.md` + `AUTOCONVERSION_SUPPLEMENT.md` + `UNIFIED_CONFIG_SUPPLEMENT.md`
> **Focus:** How FDEs use deterministic SDK hooks to bridge probabilistic LLM reasoning with messy legacy systems, SOC2/HIPAA boundaries, and billing constraints in customer-facing & on-prem agent swarms.

**Source repo:** `Exercise-3/` — Prerequisite Gate for Financial Operations · **Model:** `claude-haiku-4-5-20251001`

---

## Why This Document Exists

Prompt persuasion fails in enterprise deployments. An FDE does **not** rely on "please verify before refunding" — they enforce deterministic operational guardrails in code at the hook perimeter. Each hook type maps to a distinct enterprise concern:

| Hook | Enterprise Concern | FDE Principle |
|------|-------------------|---------------|
| `PreToolUse` | Client boundary protection & runaway cost gating | Block before damage reaches customer infra |
| `PostToolUse` | Context budgeting & regulatory data cleansing | Sanitize & compress before coordinator memory |
| `SubagentStart` | Observability, tenant isolation & infra wiring | Inject trace / tenant / resource pointers at birth |
| `SubagentStop` | Client acceptance testing & handoff QA | Unit-test the spoke before it returns to hub |
| Subagent-scoped `Pre/PostToolUse` | Least-privilege RBAC per persona | Scope policy to persona, not to system |

---

## 1. `PreToolUse` Hooks: Client Boundary Protection & Runaway Cost Gating

> Uncontrolled tool execution → client production outages, data corruption, breached cloud spend.

### 1.1 Preventing Runaway Tenant Spawning

**Problem:** In multi-tenant enterprise deployments, an unconstrained coordinator attempting open-ended decomposition can trigger cascading subagent spawns — a self-inflicted denial-of-service on customer infrastructure.

**FDE Hook:**

```python
# PreToolUse on Agent/Task — concurrency quota gate
def handle_pre_tool_use(payload):
    if payload["tool_name"] in ("Agent", "Task"):
        tenant_tier = get_tenant_tier(payload)  # from session / org header
        concurrent = count_active_spawns(tenant_tier)
        quota = {"free": 2, "enterprise": 20}[tenant_tier]
        if concurrent >= quota:
            return {"decision": "block",
                    "reason": f"Tenant {tenant_tier} quota {quota} exceeded — dispatch rejected."}
    return {"decision": "allow"}
```

Wired as `hooks.PreToolUse(matcher="Agent")` — only hook that can block spawning (`hooks.py:92-101`, `gate.py:109-142`). `SubagentStart` (`hooks.py:46-55`) cannot block — it fires after commit.

### 1.2 Delegation-of-Authority (DoA) Transaction Gates

**Problem:** Customer finance teams forbid autonomous software from issuing funds without human sign-off.

**FDE Hook:** Mount `PreToolUse` on ERP/SAP tools (`process_refund`, `create_purchase_order`). If `amount > $500` (or departmental authorization limit), intercept → post approval ticket to ServiceNow/Slack → block until authorized human signs off. Same pattern as `hooks.py:138-164` billing cap (`if amount > 500 → block → supervisor`) and `gate.py:65-95` prerequisite gate — different predicate, same deterministic mechanism.

### 1.3 Write/Mutate Defense on Production DBs

**Problem:** Client DBAs rarely grant AI write permissions without hard guardrails.

**FDE Hook:** Parse SQL AST in `PreToolUse` before `execute_sql` reaches the cluster. If `DROP`/`ALTER`/`UPDATE`/`DELETE` appears in a `reporting_subagent`'s payload (authorized only for `SELECT`), abort immediately. `migration_subagent` gets a different scoped hook enforcing table-locking timeouts & rollback semantics instead — see `SUBAGENT_SCOPED_SUPPLEMENT.md:3.4` for subagent-scoped SQL interception.

> **Exam trap:** `PreToolUse` is the **only** hook that can block `Agent` spawning — `SubagentStart` is observational only (`WORKFLOW_ENFORCEMENT.md:6.1`).

**Pointer:** `Exercise-3/gate.py:145-165` (`pre_tool_use_gate_hook`), `Exercise-3/hooks.py:82-108` (`handle_pre_tool_use`), `Exercise-3/hooks.py:138-164` (`SUBAGENT_HOOKS_EXAMPLE` billing cap).

---

## 2. `PostToolUse` Hooks: Context Budgeting & Regulatory Data Cleansing

> Raw outputs from REST endpoints, log servers, SQL instances are noisy, verbose, and contain sensitive records.

### 2.1 PII/HIPAA Sanitization at the Network Edge

**Problem:** When an internal agent queries customer transaction tables, SSNs, credentials, or patient data can leak into model memory and downstream logs.

**FDE Hook:** Deterministic regex/NER redaction scrubber in `PostToolUse` — `PII_PATTERNS` at `hooks.py:320-325` — runs **before** raw DB output hits coordinator context window:

```python
# hooks.py:330-438 — PII redaction branch
for pat, repl in PII_PATTERNS:
    sanitized = pat.sub(repl, sanitized)
return {"updatedToolOutput": sanitized}
```

Satisfies client Infosec and compliance audits without prompt reliance. See `POSTTOOLUSE_SUPPLEMENT.md:3.3`.

### 2.2 Context Window Optimization on Heavy Enterprise Payloads

**Problem:** Client tools return massive JSON payloads or megabyte-scale log traces → `model_context_window_exceeded` or inflated API bills.

**FDE Hook:** `PostToolUse` prunes redundant keys, summarizes error distributions, forwards only high-signal metrics via `updatedToolOutput`:

```python
# hooks.py:430-435 — verbose truncation (production: semantic summarize)
if len(output_str) > 8000:
    return {"updatedToolOutput": output_str[:7500] + "\n[truncated — summarized 50k→1.5k]"}
```

See `POSTTOOLUSE_SUPPLEMENT.md:3.2` (50k→1.5k) and `WORKFLOW_ENFORCEMENT.md:6.2`.

### 2.3 Provenance & Metadata Envelope Injection

**Problem:** Every claim in a generated synthesis report must reference internal source systems for enterprise auditability.

**FDE Hook:** When a web/internal document search subagent completes (`Agent`/`Task` tool), `PostToolUse` wraps raw text + metadata (`source_url`, `doc_id`, `version_timestamp`) into a strict dict envelope via `updatedToolOutput` — see `hooks.py:393-418` metadata structuring (`findings[].setdefault("source_url", ...)`). Guarantees downstream synthesis has citations, eliminating attribution failures (`Exercise-2/TEST_LOGS.md:118-126`).

> **Exam trap:** `PostToolUse` is the **only** hook that can transform coordinator view via `updatedToolOutput` — `SubagentStop` can only `block` (`WORKFLOW_ENFORCEMENT.md:6.2`).

**Pointer:** `Exercise-3/hooks.py:330-438`, `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md`.

---

## 3. `SubagentStart` Hooks: Observability, Tenant Isolation & Infrastructure Wiring

> Hub-and-spoke isolation means subagents have zero ambient awareness of session state, telemetry traces, or scratchpad stores.

### 3.1 OpenTelemetry Distributed APM Across Agent Lifecycles

**Problem:** Orphaned subagent turns make root-cause analysis impossible in client Datadog/Jaeger dashboards.

**FDE Hook:** `SubagentStart` extracts coordinator's active `trace_id`, starts a child span, injects `traceparent` headers via `additionalContext`:

```python
def handle_subagent_start(payload):
    child = get_current_span().start_child(f"subagent:{payload['subagent_type']}")
    return {"additionalContext": f"traceparent: 00-{child.trace_id}-{child.span_id}-01"}
```

See `WORKFLOW_ENFORCEMENT.md:6.3` Technical 1, `hooks.py:84-118`.

### 3.2 Multi-Tenant Compliance & SLA Ingestion

**Problem:** Deployments serve varying client tiers with different contractual rules and data residency constraints.

**FDE Hook:** Reads `organization_id` from session state, dynamically injects EU-only processing constraints (`"EU-only processing; do not route to US nodes"`) and customer SLA parameters into `additionalContext` without hardcoding prompts — see `WORKFLOW_ENFORCEMENT.md:6.3` Business 1-2.

### 3.3 Dynamic Ephemeral Resource Pointers

**Problem:** Subagents analyzing large artifacts (parsed PDF dumps, telemetry CSVs) would overwhelm context windows if passed directly via prompts.

**FDE Hook:** Injects pointers to external cache stores (S3 pre-signed URIs, Redis keys) + remaining token budgets via `additionalContext`, letting isolated subagent fetch only what it needs — see `WORKFLOW_ENFORCEMENT.md:8` / `POSTTOOLUSE_SUPPLEMENT.md:4` (budget + cache injection).

> **Trap:** Never rely on `SubagentStart` to block spawning — use `PreToolUse` on `Agent`/`Task` (`hooks.py:92-101`).

**Pointer:** `Exercise-3/hooks.py:84-118`, `Exercise-3/WORKFLOW_ENFORCEMENT.md:6.3` + `§8`.

---

## 4. `SubagentStop` Hooks: Client Acceptance Testing & Handoff Quality Gates

> FDEs treat `SubagentStop` as an automated unit-test suite before a spoke exits — `decision: "block"` + `reason` forces re-entry.

### 4.1 Deterministic Schema & Pydantic Validation

**Scenario:** Extraction subagent converts unstructured invoices/legal contracts into DB rows — models can emit invalid JSON keys or hallucinated types.

**FDE Hook:** Fast schema validator inside `SubagentStop`; if validation fails → `decision: "block"` with schema traceback → forces subagent to re-parse before coordinator receives it. See `SUBAGENTSTOP_SUPPLEMENT.md:4.1` (`user_id` vs `userId`).

### 4.2 Mandatory Regulatory Disclosure Enforcer

**Scenario:** Output delivered to clients in regulated financial/healthcare workflows must contain statutory disclosures.

**FDE Hook:** `SubagentStop` verifies mandatory compliance language (`APR`, `SEC Rule 206`, risk warnings) before allowing completion — see `SUBAGENTSTOP_SUPPLEMENT.md:3.1`. Missing → `block: "Missing mandatory SEC Rule 206 disclosure"`.

### 4.3 Zero-Defect Code Generation Gate

**Scenario:** Subagent refactoring legacy client code must not return untested code.

**FDE Hook:** On `SubagentStop`, execute `pytest`/linters in sandbox (provisioned via `SubagentStart` ephemeral sandbox). If test suite fails → `block` + compiler errors → subagent debugs immediately. See `SUBAGENTSTOP_SUPPLEMENT.md:4.3`.

**Pointer:** `Exercise-3/hooks.py:120-260`, `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md`, `Exercise-3/handoff.py:36-55` (`is_complete()`).

---

## 5. Subagent-Scoped Hooks: Least-Privilege RBAC

> An internal enterprise assistant must not expose the same execution capabilities across functional personas.

### 5.1 Role-Based Sensitive Tool Gating

**Scenario:** IT triage assistant deploys `identity_access_subagent` alongside `general_helpdesk_subagent`. Only the identity subagent should reset credentials.

**FDE Hook:** Subagent-scoped `PreToolUse` defined in `AgentDefinition` frontmatter — credential-reset hook fires exclusively for `identity_access_subagent`; `general_helpdesk_subagent` has no such capability. See `SUBAGENT_SCOPED_SUPPLEMENT.md:3.1-3.2` (procurement vs support, NDA redlining).

```python
# SubagentDefinition for identity_access_subagent — scoped hook
{"hooks": {"PreToolUse": [{"matcher": "reset_credential",
   "hooks": [{"type": "command", "command": "python hooks/credential_gate.py"}]}]}}
```

### 5.2 Asymmetric Network Egress Controls

**Scenario:** Data exfiltration risk in strict enterprise environments.

**FDE Hook:** Scoped network egress hooks — only designated web-crawling subagents can initiate external HTTPS requests; internal analytical subagents remain air-gapped from the public internet. Implemented as subagent-scoped `PreToolUse` on `WebFetch`/`WebSearch` matchers.

### 5.3 Full Least-Privilege Matrix (6 Patterns)

| Persona A (scoped hook) | Persona B (different/no hook) | Mechanism | File |
|--------------------------|-------------------------------|-----------|------|
| `procurement_subagent` — `$500` PO cap | `customer_support_subagent` — `$25` credit gate | Scoped `PreToolUse` on `create_purchase_order` | `SUBAGENT_SCOPED_SUPPLEMENT.md:3.1` |
| `nda_review_subagent` — blocks indemnification edits | `external_counsel_subagent` — broader drafting | Scoped `PreToolUse` on `Edit` with clause matcher | `SUBAGENT_SCOPED_SUPPLEMENT.md:3.2` |
| `hr_benefits_subagent` — entitlement-gated salary fields | `it_directory_subagent` — strips payroll/SSN | Scoped `PostToolUse` on `query_employee_db` | `SUBAGENT_SCOPED_SUPPLEMENT.md:3.3` |
| `reporting_subagent` — blocks DDL/DML via AST | `migration_subagent` — table-lock/timeout enforcement | Scoped `PreToolUse` on `execute_sql` | `SUBAGENT_SCOPED_SUPPLEMENT.md:3.4` |
| `log_analyzer_subagent` — compresses MB traces → 10-line report | `status_checker_subagent` — bypasses compression | Scoped `PostToolUse` with `updatedToolOutput` | `SUBAGENT_SCOPED_SUPPLEMENT.md:3.5` |
| `untrusted_code_evaluator` — injects sandbox token | `documentation_indexer` — local disk, no sandbox | Scoped `PreToolUse` on `bash_execute` | `SUBAGENT_SCOPED_SUPPLEMENT.md:3.6` |

> Subagent-scoped hooks align with least-privilege scoping — blanket coordinator hooks would pollute unprivileged personas with irrelevant checks.

**Registration syntax (SDK dictionary):**

```python
ClaudeCodeOptions(
    hooks={...},  # coordinator hooks
    agents={
        "procurement_subagent": AgentDefinition(
            description="Handles PO creation",
            prompt="You handle procurement...",
            tools=["query_catalog", "create_purchase_order"],
            hooks={  # ← scoped exclusively to this worker
                "PreToolUse": [{"matcher": "create_purchase_order",
                                "hooks": [{"type": "command", "command": "python hooks/procurement_cap.py"}]}]
            }
        )
    }
)
```

**Pointer:** `Exercise-3/hooks.py:441-476` (`SUBAGENT_HOOKS_EXAMPLE`), `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md`.

---

## 6. Stop → SubagentStop Auto-Conversion: Decentralized, Declarative Policy Enforcement (FDE)

> **Core enterprise problem:** Monolithic coordinator scripts maintaining custom exit listeners for dozens of subagents are messy and un-auditable. FDEs instead package each subagent as a self-contained, auditable deployment unit where **persona + allowed tools + completion gates live in a single frontmatter manifest**. When the subagent's agentic loop signals `end_turn`, the runtime intercepts it deterministically before handing control back to the hub.

**Mechanism:** `Stop` declared in subagent frontmatter auto-converts to `SubagentStop` at runtime — `hooks.py:642-670` (`AUTO_CONVERSION_DOC` + `FDE_DECLARATIVE_FRONTMATTERS`). Coordinator needs no exit listener; policy travels with the spoke. Full deep dive: `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md`.

```
Frontmatter manifest:  description + prompt + tools + hooks.Stop (declarative policy)
         ↓ runtime
Subagent loop:  tool_use → … → end_turn → [Stop → SubagentStop gate: allow or block+reason → re-enter loop]
         ↓ only on allow
Coordinator hub (unpolluted)
```

### 6.1 Enterprise Procurement Delegated Authority Gating (SAP/Coupa)

**FDE Problem:** CFOs / audit teams will not approve autonomous procurement bots if LLM can trigger commitments beyond policy limits.

**FDE Frontmatter:** Threshold declared as `Stop` hook — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["procurement_delegated_authority"]`:

```yaml
hooks:
  Stop: [{hooks: [{type: command, command: "python hooks/procurement_authority_gate.py --threshold 10000"}]}]
```

If PO > $10,000 → `decision: "block"` → routing to ServiceNow/PagerDuty before coordinator processes order. Deterministic exception — authority taken from model discretion.

### 6.2 Legal Operations & Contract Redline Verification

**FDE Problem:** Corporate legal cannot risk automated assistant returning contracts with missing indemnification caps.

**FDE Frontmatter:** `Stop` regex/AST validation — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["legal_redline_verification"]`:

```yaml
hooks:
  Stop: [{hooks: [{type: command, command: "python hooks/legal_redline_gate.py --check indemnification,liability_cap,termination"}]}]
```

Upon attempted exit, hook scans draft for mandatory clauses; missing → `block` + feeds missing clause back into prompt for autonomous revision within isolated loop.

### 6.3 Enterprise Support Process Compliance (CRM Audit IDs & CSAT)

**FDE Problem:** Support agents closing tickets without CRM audit records corrupt telemetry and violate SLA reporting.

**FDE Frontmatter:** `Stop` API check vs Zendesk/Salesforce — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["support_crm_compliance"]`:

```yaml
hooks:
  Stop: [{hooks: [{type: command, command: "python hooks/crm_audit_gate.py --check audit_id,resolution_tags"}]}]
```

Guarantees business process continuity — forgotten audit step → `block` with deterministic error, keeping metrics intact without manager auditing.

### 6.4 Sandboxed Git Pre-Commit & Unit Test Gating

**FDE Problem:** LLM reports "task completed" despite syntax errors / failing regressions.

**FDE Frontmatter:** Shell-level `Stop` — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandboxed_codegen_gate"]`:

```yaml
hooks:
  Stop: [{hooks: [{type: command, command: "pytest tests/ -q && ruff check ."}]}]
```

Zero-defect at sandbox perimeter — tests fail → `block` + `stderr` trace into subagent's message array; coordinator unpolluted.

### 6.5 Ephemeral Sandbox Tear-Down & Secret Revocation (Cloud FinOps)

**FDE Problem:** ETL/infrastructure subagents provision scratch schemas + short-lived AWS IAM tokens that become expensive orphaned vulnerabilities.

**FDE Frontmatter:** Cleanup `Stop` — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandbox_teardown"]`:

```yaml
hooks:
  Stop: [{hooks: [{type: command, command: "terraform destroy -auto-approve && aws iam delete-access-key --user-name temp-etl"}]}]
```

Guarantees hygiene + SOC2 — auto-triggers even on crash, decoupled from coordinator logic.

### 6.6 Strict Output JSON Schema & Metadata Provenance Enforcement

**FDE Problem:** LLM subtly alters JSON casing or drops citation URLs → downstream DB/parser crashes and attribution failures.

**FDE Frontmatter:** Pydantic/JSON-schema validator — `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["schema_provenance_gate"]`:

```yaml
hooks:
  Stop: [{hooks: [{type: command, command: "python hooks/validate_schema_provenance.py --schema Finding --require source_url,page_number"}]}]
```

Guarantees data integrity before handoff — `block` with exact traceback → subagent fixes serialization before coordinator aggregates.

### 6.7 Chaining Multiple Validations in a Single Stop Hook — Frontmatter YAML

```yaml
# hooks.py:FDE_DECLARATIVE_FRONTMATTERS["chained_validations"]
hooks:
  Stop:
    - hooks:
        - {type: command, command: "python hooks/validate_schema.py"}
        - {type: command, command: "python hooks/check_audit_id.py"}
        - {type: command, command: "pytest tests/ -q"}
```

Each command's non-zero exit or `decision:block` halts exit; runtime aggregates reasons. No coordinator wiring needed.

**Pointer:** `Exercise-3/hooks.py:642-760` (`AUTO_CONVERSION_DOC` + `FDE_DECLARATIVE_FRONTMATTERS`), `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md`, `Exercise-3/WORKFLOW_ENFORCEMENT.md:6.6`.

---

## 7b. End-to-End FDE Deployment Pattern (Unified Contract View)

```
ClaudeCodeOptions(hooks={  ← deployment contract enterprise signs
  PreToolUse:  {process_refund/create_purchase_order: $500 ServiceNow gate; Agent/Task: spawning; execute_sql: AST}
  PostToolUse: {Agent/Task/Read/query_employee_db: PII scrub + provenance envelope + context prune + OTel log}
  SubagentStart: {trace_id child span + EU residency + SLA tier + sandbox provision + cache_key/budget}
  SubagentStop:  {PO validation, schema/provenance, CRM audit/CSAT, pytest/ruff, sandbox teardown}
  agents: {procurement/NDA/HR/…: scoped hooks + Stop→SubagentStop declarative gates}
})
     ↓ runtime enforces deterministic exception per operation — no ad-hoc scripts scattered
```

See `UNIFIED_CONFIG_SUPPLEMENT.md:5` for error-handling rollback pattern (PostToolUse sanitized `error_code` + SubagentStop rollback audit).

---

## 8. End-to-End FDE Deployment Pattern

```
Coordinator (enterprise orchestrator)
  ├─ PreToolUse (Agent/Task) — quota/exfiltration gate
  ├─ SubagentStart — inject trace_id + tenant SLA + cache_key + budget_remaining
  ├─ [Spoke: procurement_subagent — scoped PreToolUse $500 cap — PostToolUse redaction]
  ├─ [Spoke: hr_benefits_subagent — scoped PostToolUse salary entitlement]
  ├─ PostToolUse (Agent) — sanitize PII + wrap provenance + compress logs + inject telemetry footer
  └─ SubagentStop — validate schema / disclosure / provenance / tests → block+reason or allow
         ↓
  HandoffSummary (5 fields + concerns[]) — unified, auditable, compliant
```

Telemetry (`SubagentStart` span + `PostToolUse` footer) flows to Datadog/Prometheus; human-in-the-loop escalation (`PreToolUse` $500+ → ServiceNow/Slack ticket) blocks execution until sign-off; audit trail (`HandoffSummary` + trace + cost-center tagging) satisfies SOC2/HIPAA.

---

## 7. Unified Configuration `ClaudeCodeOptions(hooks={...})` — Production Deployment Contract (FDE)

> From an FDE perspective, `ClaudeCodeOptions(hooks={...})` is not just syntax — it is the **production deployment contract**. Enterprise buyers (InfoSec, DBA, CFO) do not trust probabilistic LLM reasoning with core systems; they demand deterministic, auditable software gates. The unified config enforces the "deterministic exception" across the entire agent lifecycle without scattering ad-hoc scripts.

**Canonical wiring (auditable manifest):** `Exercise-3/hooks.py:795-860` (`UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT` — `PreToolUse`/`PostToolUse`/`SubagentStart`/`SubagentStop` in one contract). Full deep dive: `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md`.

### 7.1 Delegated Financial Authority & ERP Spend Protection

**FDE Problem:** Procurement leaders (SAP/Coupa) refuse autonomous execution if model can hallucinate zero or re-order unchecked.

**FDE Unified Implementation:** `PreToolUse` inspects payment payloads; if order > $500, hook pauses execution and forwards JSON payload to ServiceNow/Slack approval queue; simultaneously, `SubagentStop` gate in same unified manifest validates authorized PO number was received before allowing purchasing agent to finalize (`hooks.py:UNIFIED_HOOKS_CONFIG` `PreToolUse:create_purchase_order` + `SubagentStop`). See `UNIFIED_CONFIG_SUPPLEMENT.md:3.1`.

**Value:** Delegation-of-authority enforced in code — customer signs off because financial rules are immutable, independent of prompt behavior.

### 7.2 End-to-End Regulatory Compliance (GDPR/HIPAA) & Sanitization

**FDE Problem:** Legal/security will fail review if raw patient records, banking secrets, or EU citizen data persist in unencrypted LLM context windows.

**FDE Unified Implementation:** `SubagentStart` injects tenant residency constraints (`"Route only to EU AWS endpoints"`) via `additionalContext`; unified `PostToolUse` interceptor scrubs every DB query result with deterministic regex (`PII_PATTERNS` at `hooks.py:320-325`) before history append (`UNIFIED_CONFIG_SUPPLEMENT.md:3.2`).

**Value:** Regulatory perimeter defense — FDE proves to auditors PII never enters message array, meeting SOC2/HIPAA at network edge.

### 7.3 Enterprise Support SLA & Customer CSAT Protection

**FDE Problem:** Tier-2 support subagents often exit prematurely when problems get complex, reporting false resolution and destroying CSAT.

**FDE Unified Implementation:** `SubagentStart` inspects CRM tier (Enterprise Platinum) and injects SLAs + entitlement policies; `SubagentStop` intercepts completion — if subagent forgot audit ID or left inquiry unaddressed → `decision: "block"` → back into loop (`UNIFIED_CONFIG_SUPPLEMENT.md:3.3`).

**Value:** Protects account retention deterministically — adheres to client support SOPs without manual ticket auditing.

### 7.4 Distributed APM Tracing (OpenTelemetry Across Subagent Boundaries)

**FDE Problem:** Subagents execute in isolated stateless sessions — APM dashboards (Datadog, Jaeger, Dynatrace) show broken, unlinked traces.

**FDE Unified Implementation:** `SubagentStart` extracts coordinator `trace_id`, spins child span, injects propagation headers via `additionalContext`; `PostToolUse` logs latencies/status codes/payload sizes to active child span (`UNIFIED_CONFIG_SUPPLEMENT.md:4.1`).

**Value:** Restores complete observability — full end-to-end flame graphs without polluting system prompts.

### 7.5 Dynamic Context Budgeting & Provenance Metadata Retention

**FDE Problem:** 100-page vendor agreements / log dumps trigger `model_context_window_exceeded`; raw stripping causes attribution failures.

**FDE Unified Implementation:** `PostToolUse` intercepts raw outputs, prunes boilerplate, binds claims with `source_url`/`page_number` via `updatedToolOutput`; `SubagentStop` audits finding array — missing citations → `block` handoff (`UNIFIED_CONFIG_SUPPLEMENT.md:4.2`).

**Value:** Solves context bloat while systematically preventing attribution failures — coordinator stays under token limits with strictly cited evidence.

### 7.6 Ephemeral Sandbox Provisioning & Automated Regression Testing

**FDE Problem:** Coding/migration subagents hand back broken syntax or leave expensive containers running in customer cloud.

**FDE Unified Implementation:** `SubagentStart` provisions isolated scratch container, passes tokens via `additionalContext`; `SubagentStop` triggers containerized `pytest && ruff check .` — if tests fail → `decision: "block"` + stack trace into subagent loop; completion lifecycle tears down container and revokes IAM credentials (`UNIFIED_CONFIG_SUPPLEMENT.md:4.3`).

**Value:** Decouples infrastructure lifecycle from agent reasoning — zero-defect deliveries + FinOps protection against orphaned compute.

> **Next:** Error-handling rollbacks when downstream tools fail — see `UNIFIED_CONFIG_SUPPLEMENT.md:5` (PostToolUse sanitized `error_code` + SubagentStop rollback audit in same manifest).

**Pointer:** `Exercise-3/hooks.py:795-860` (`UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT`), `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md`, `Exercise-3/WORKFLOW_ENFORCEMENT.md:6.7`.

---

## 8. Pointers — Where to Find Each Concept

| FDE Concern | Code Pointer | Doc Pointer |
|-------------|--------------|-------------|
| Runaway tenant spawning gate | `hooks.py:282-314` `handle_pre_tool_use` `Agent/Task` branch | This doc §1.1 + `WORKFLOW_ENFORCEMENT.md:6.1` |
| DoA / $500 transaction gate | `gate.py:65-95` `gated_process_refund`, `hooks.py:138-164` billing cap | This doc §1.2 + `WORKFLOW_ENFORCEMENT.md:6.1` |
| SQL AST write defense | `hooks.py` subagent-scoped `execute_sql` matcher | This doc §1.3 + `SUBAGENT_SCOPED_SUPPLEMENT.md:3.4` |
| PII/HIPAA redaction | `hooks.py:320-325` `PII_PATTERNS`, `hooks.py:330-438` | This doc §2.1 + `POSTTOOLUSE_SUPPLEMENT.md:3.3` |
| Context window optimization | `hooks.py:430-435` pruning | This doc §2.2 + `POSTTOOLUSE_SUPPLEMENT.md:3.2` |
| Provenance envelope | `hooks.py:393-418` `findings[].setdefault` | This doc §2.3 + `POSTTOOLUSE_SUPPLEMENT.md:3.1` |
| OTel span propagation | `hooks.py:84-118` `handle_subagent_start` | This doc §3.1 + `WORKFLOW_ENFORCEMENT.md:6.3` |
| Tenant isolation & SLA | `hooks.py:84-118` + `gate.py:27-46` `SessionState` | This doc §3.2 + `WORKFLOW_ENFORCEMENT.md:6.3` |
| Ephemeral resource pointers | `hooks.py:54` `additionalContext` pattern | This doc §3.3 + `WORKFLOW_ENFORCEMENT.md:8` |
| Schema / Pydantic validation | `hooks.py:120-260` `handle_subagent_stop` | This doc §4.1 + `SUBAGENTSTOP_SUPPLEMENT.md:4.1` |
| Disclosure enforcer | `hooks.py:120-260` `REQUIRED_DISCLOSURES` | This doc §4.2 + `SUBAGENTSTOP_SUPPLEMENT.md:3.1` |
| Test suite gate | `hooks.py:120-260` `pytest/coverage` branch | This doc §4.3 + `SUBAGENTSTOP_SUPPLEMENT.md:4.3` |
| RBAC — per-persona scoping | `hooks.py:441-476` `SUBAGENT_HOOKS_EXAMPLE` | This doc §5 + `SUBAGENT_SCOPED_SUPPLEMENT.md` |
| SDK registration syntax | `hooks.py:199-211` `UNIFIED_HOOKS_CONFIG` | This doc §5.3 + `WORKFLOW_ENFORCEMENT.md:6` |
| **FDE auto-conversion (declarative $10k/procurement)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["procurement_delegated_authority"]` | This doc §6.1 + `AUTOCONVERSION_SUPPLEMENT.md:3.1` |
| **FDE auto-conversion (legal redline)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["legal_redline_verification"]` | This doc §6.2 + `AUTOCONVERSION_SUPPLEMENT.md:3.2` |
| **FDE auto-conversion (CRM audit)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["support_crm_compliance"]` | This doc §6.3 + `AUTOCONVERSION_SUPPLEMENT.md:3.3` |
| **FDE auto-conversion (pytest/ruff)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandboxed_codegen_gate"]` | This doc §6.4 + `AUTOCONVERSION_SUPPLEMENT.md:4.1` |
| **FDE auto-conversion (tear-down/SOC2)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandbox_teardown"]` | This doc §6.5 + `AUTOCONVERSION_SUPPLEMENT.md:4.2` |
| **FDE auto-conversion (schema/provenance)** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["schema_provenance_gate"]` | This doc §6.6 + `AUTOCONVERSION_SUPPLEMENT.md:4.3` |
| **FDE chained validations YAML** | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["chained_validations"]` | This doc §6.7 + `AUTOCONVERSION_SUPPLEMENT.md:5` |
| Auto-conversion definition | `hooks.py:642-670` `AUTO_CONVERSION_DOC` | This doc §6 + `AUTOCONVERSION_SUPPLEMENT.md:1` + `WORKFLOW_ENFORCEMENT.md:6.6` |
| **FDE unified contract (deployment)** | `hooks.py:795-860` `UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT` | This doc §7 + `UNIFIED_CONFIG_SUPPLEMENT.md:1` + `WORKFLOW_ENFORCEMENT.md:6.7` |
| **FDE unified — delegated authority ($500)** | `hooks.py:UNIFIED_HOOKS_CONFIG:PreToolUse:create_purchase_order` + `SubagentStop` | This doc §7.1 + `UNIFIED_CONFIG_SUPPLEMENT.md:3.1` |
| **FDE unified — GDPR/HIPAA sanitization** | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:query_employee_db + SubagentStart` | This doc §7.2 + `UNIFIED_CONFIG_SUPPLEMENT.md:3.2` |
| **FDE unified — SLA/CSAT (tier → block)** | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart/SubagentStop` | This doc §7.3 + `UNIFIED_CONFIG_SUPPLEMENT.md:3.3` |
| **FDE unified — OTel APM (trace → flame graph)** | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart + PostToolUse:Agent` | This doc §7.4 + `UNIFIED_CONFIG_SUPPLEMENT.md:4.1` |
| **FDE unified — context + provenance** | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:Agent + SubagentStop` | This doc §7.5 + `UNIFIED_CONFIG_SUPPLEMENT.md:4.2` |
| **FDE unified — sandbox + regression + teardown** | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart + SubagentStop` | This doc §7.6 + `UNIFIED_CONFIG_SUPPLEMENT.md:4.3` |
| **FDE unified — error rollbacks** | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:execute_sql + SubagentStop` | `UNIFIED_CONFIG_SUPPLEMENT.md:5` |

---

*Generated as FDE companion to `WORKFLOW_ENFORCEMENT.md` + `CODE_MAPPING_POINTER.md` + `POSTTOOLUSE_SUPPLEMENT.md` (357 lines) + `SUBAGENTSTOP_SUPPLEMENT.md` (255 lines) + `SUBAGENT_SCOPED_SUPPLEMENT.md` + `AUTOCONVERSION_SUPPLEMENT.md` + `UNIFIED_CONFIG_SUPPLEMENT.md`. Run `python Exercise-3/agent.py` (mocked) to verify gate + handoff + multi-concern; see `Exercise-3/FDE_PERSPECTIVE.md` for deployment pattern.*

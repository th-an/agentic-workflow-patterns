# Unified Configuration `ClaudeCodeOptions(hooks={...})` — FDE Production Deployment Contract (Supplement)

> **Companion to** `WORKFLOW_ENFORCEMENT.md` §6.7 + `hooks.py:795-860` (`UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT`) + `FDE_PERSPECTIVE.md:7`
> **Focus:** Why the unified config is not syntax — it is the deterministic, auditable software gate enterprise buyers sign off on.

---

## 1. Core Definition — What the Unified Config Is

From an FDE perspective, `ClaudeCodeOptions(hooks={...})` is the **production deployment contract**. Enterprise buyers (InfoSec, DBA teams, CFO offices) do not trust probabilistic LLM reasoning with core systems — they demand deterministic, auditable software gates.

The unified configuration serves as the FDE's **programmatic integration layer**: it enforces the **"deterministic exception"** across the entire agent lifecycle without scattering ad-hoc scripts across client environments.

```python
# Single auditable manifest — no scattered exit listeners
ClaudeCodeOptions(
    hooks={
        "PreToolUse":  [...],  # perimeter gates: spend, spawning, SQL mutation
        "PostToolUse": [...],  # sanitization, context budgeting, provenance, APM
        "SubagentStart": [...],# tenant residency, SLA, OTel, ephemeral resources
        "SubagentStop": [...], # acceptance testing, schema, provenance, teardown
    },
    agents={
        "procurement_subagent": AgentDefinition(
            description="Handles PO creation",
            prompt="You handle procurement...",
            tools=["create_purchase_order"],
            hooks={"PreToolUse": [...], "Stop": [...] }  # scoped + auto-converted
        )
    }
)
```

- **File:** `Exercise-3/hooks.py:795-860` (`UNIFIED_HOOKS_CONFIG` + `FDE_UNIFIED_DEPLOYMENT_CONTRACT`)
- **Doc:** `Exercise-3/WORKFLOW_ENFORCEMENT.md:6.7` + `Exercise-3/FDE_PERSPECTIVE.md:7`
- **Principle:** One contract, full lifecycle — deterministic exception replaces LLM discretion per operation.

---

## 2. Why Unified vs Scattered Scripts

| Scattered anti-pattern | Unified contract |
|---|---|
| Coordinator script with ad-hoc `validate()` calls before each tool | Declarative `PreToolUse` matchers — every `process_refund` / `create_purchase_order` gated |
| Manual regex after DB query scattered across tools | `PostToolUse` interceptors on `Agent` / `query_employee_db` / `Read` — PII never enters history |
| Ticket-closure check duplicated in support agent code | `SubagentStop` gate — CRM audit ID / SLA enforced before hub sees result |
| Tracing headers manually injected in prompts | `SubagentStart` + `PostToolUse` — OTel child span + latency footer, no prompt pollution |
| Sandbox setup/cleanup in agent Python | `SubagentStart` provision + `SubagentStop` teardown — decoupled infra lifecycle |

Customer signs off because financial rules are immutable and independent of prompt behavior — auditor reviews one `ClaudeCodeOptions` manifest, not dozens of scripts.

---

## 3. Three Business Use Cases (Enterprise Deployment Perspective)

### 3.1 Delegated Financial Authority & ERP Spend Protection

*The FDE Problem:* Procurement leaders (SAP/Coupa) refuse autonomous execution if a model can hallucinate a zero or re-order inventory unchecked.

*FDE Implementation via Unified Hooks:* — `hooks.py:FDE_UNIFIED_DEPLOYMENT_CONTRACT` / `WORKFLOW_ENFORCEMENT.md:6.7.1`

```python
UNIFIED_HOOKS_CONFIG = {
    "PreToolUse": [
        {"matcher": "create_purchase_order",
         "hooks": [{"type": "command", "command": "python hooks/delegated_authority_gate.py --threshold 500"}]},
        # Hallucinated zero → payload has amount=0; gate still validates against policy
    ],
    "SubagentStop": [
        {"hooks": [{"type": "command", "command": "python hooks/po_number_validation.py"}]},
        # Validates authorized PO number received before allowing purchasing agent to finalize
    ]
}
```

- `PreToolUse` inspects payment payloads; if order value > $500, hook pauses execution and forwards JSON payload to ServiceNow/Slack approval queue (`hooks.py:SCOPED_PRE_TOOL_USE_HANDLERS["procurement_subagent"]` / `FDE_DECLARATIVE_FRONTMATTERS["procurement_delegated_authority"]`).
- Simultaneously, `SubagentStop` gate in same unified manifest validates authorized PO number was received before allowing purchasing agent to finalize.

*FDE Value:* Solves organizational risk by enforcing delegation-of-authority policy in code — customer signs off because financial rules are immutable and independent of prompt behavior.

### 3.2 End-to-End Regulatory Compliance (GDPR/HIPAA) & Sanitization

*The FDE Problem:* Client legal/security will fail review if raw patient records, banking secrets, or EU citizen data persist in unencrypted LLM context windows.

*FDE Implementation via Unified Hooks:* — `hooks.py:UNIFIED_HOOKS_CONFIG` `PostToolUse` + `SubagentStart`

```python
UNIFIED_HOOKS_CONFIG = {
    "SubagentStart": [
        {"hooks": [{"type": "command", "command": "python hooks/tenant_residency_inject.py"}]},
        # Injects "Route only to EU AWS endpoints" via additionalContext
    ],
    "PostToolUse": [
        {"matcher": "query_employee_db", "hooks": [{"type": "command", "command": "python hooks/pii_scrub.py"}]},
        {"matcher": "Read", "hooks": [{"type": "command", "command": "python hooks/pii_scrub.py"}]},
        {"matcher": "Agent", "hooks": [{"type": "command", "command": "python hooks/pii_scrub.py"}]},
    ]
}
```

- `SubagentStart` injects dynamic tenant residency constraints (`"Route only to EU AWS endpoints"`) directly into subagent context (`hooks.py:handle_subagent_start` → `additionalContext`).
- Unified `PostToolUse` interceptor scrubs every DB query result with deterministic regex/masking (`PII_PATTERNS` at `hooks.py:320-325` → `[REDACTED_SSN]` etc.) before appending to conversation history (`handles PostToolUse` → `updatedToolOutput`).

*FDE Value:* Guarantees regulatory perimeter defense — FDE can prove to auditors that PII never enters model's message array, meeting SOC2/HIPAA at network edge. See `POSTTOOLUSE_SUPPLEMENT.md:3.3` + `WORKFLOW_ENFORCEMENT.md:6.2`.

### 3.3 Enterprise Support SLA & Customer CSAT Protection

*The FDE Problem:* In tier-2 support, subagents often exit prematurely when problems get complex, reporting false resolution and destroying CSAT metrics.

*FDE Implementation via Unified Hooks:* — `hooks.py:UNIFIED_HOOKS_CONFIG` `SubagentStart` + `SubagentStop`

```python
UNIFIED_HOOKS_CONFIG = {
    "SubagentStart": [
        {"hooks": [{"type": "command", "command": "python hooks/sla_inject.py --tier EnterprisePlatinum"}]},
        # Inspects CRM tier, injects resolution SLA + entitlement policies via additionalContext
    ],
    "SubagentStop": [
        {"hooks": [{"type": "command", "command": "python hooks/crm_completeness_gate.py"}]},
        # If subagent forgot audit ID or left inquiry unaddressed → decision:block → re-enter loop
    ]
}
```

- `SubagentStart` inspects CRM tier (e.g., Enterprise Platinum) and injects target resolution SLAs + entitlement policies (`WORKFLOW_ENFORCEMENT.md:6.3` Business 2).
- `SubagentStop` intercepts completion; if subagent failed to address item or forgot CRM audit ID, hook returns `decision: "block"` forcing agent back into execution loop (`hooks.py:handle_subagent_stop` concerns/ audit branches + `handoff.py:is_complete`).

*FDE Value:* Protects account retention deterministically — FDE delivers autonomous workflows adhering to client support SOPs without humans auditing ticket completion. See `SUBAGENTSTOP_SUPPLEMENT.md:3.3` + `FDE_PERSPECTIVE.md:6.3`.

---

## 4. Three Technical Use Cases (Production Runtime Perspective)

### 4.1 Distributed APM Tracing (OpenTelemetry Across Subagent Boundaries)

*The FDE Problem:* Subagents execute in isolated, stateless sessions with zero inherited memory — client APM dashboards (Datadog, Jaeger, Dynatrace) show broken, unlinked traces between hub and spokes.

*FDE Implementation via Unified Hooks:* — `hooks.py:UNIFIED_HOOKS_CONFIG` `SubagentStart` + `PostToolUse`

```python
UNIFIED_HOOKS_CONFIG = {
    "SubagentStart": [{"hooks": [{"type": "command", "command": "python hooks/otel_start.py"}]}],
    "PostToolUse": [{"matcher": "Agent", "hooks": [{"type": "command", "command": "python hooks/otel_log.py"}]}],
}
# otel_start.py: extract coordinator trace_id → child span → additionalContext traceparent
# otel_log.py: log latencies / status codes / payload sizes to active child span
```

- `SubagentStart` extracts coordinator's OpenTelemetry `trace_id`, spins up child span, injects propagation headers via `additionalContext` (`hooks.py:handle_subagent_start` OTel branch).
- `PostToolUse` logs execution latencies, status codes, payload sizes directly to that active child span (`hooks.py:handle_post_tool_use` telemetry footer branch).

*FDE Value:* Restores complete system observability — client DevOps gets full end-to-end flame graphs across distributed agent turns without polluting system prompts.

### 4.2 Dynamic Context Budgeting & Provenance Metadata Retention

*The FDE Problem:* Enterprise documents (100-page vendor agreements / log dumps) trigger `model_context_window_exceeded`, while raw text stripping causes downstream synthesis to fail attribution by omitting citations.

*FDE Implementation via Unified Hooks:* — `hooks.py:UNIFIED_HOOKS_CONFIG` `PostToolUse` + `SubagentStop`

```python
UNIFIED_HOOKS_CONFIG = {
    "PostToolUse": [{"matcher": "Agent", "hooks": [{"type": "command", "command": "python hooks/provenance_envelope.py"}]}],
    "SubagentStop": [{"hooks": [{"type": "command", "command": "python hooks/provenance_audit.py"}]}],
}
# provenance_envelope.py: prune boilerplate, bind claims + source_url/page_number via updatedToolOutput
# provenance_audit.py: find missing citations → decision:block
```

- `PostToolUse` intercepts raw document outputs, prunes boilerplate, binds extracted claims with structured provenance metadata (`source_url`, `page_number`) via `updatedToolOutput` (`hooks.py:handle_post_tool_use` metadata branch).
- `SubagentStop` audits generated finding array; if citations missing → blocks handoff (`hooks.py:handle_subagent_stop` provenance branch; `SUBAGENTSTOP_SUPPLEMENT.md:4.2`).

*FDE Value:* Solves context bloat while systematically preventing attribution failures — coordinator stays well under token limits while receiving strictly cited evidence for multi-source synthesis. See `POSTTOOLUSE_SUPPLEMENT.md:3.1-3.2` + `SUBAGENTSTOP_SUPPLEMENT.md:4.2`.

### 4.3 Ephemeral Sandbox Provisioning & Automated Regression Testing

*The FDE Problem:* Coding/migration subagents routinely claim refactored but hand back broken syntax or leave expensive containers running in customer cloud.

*FDE Implementation via Unified Hooks:* — `hooks.py:UNIFIED_HOOKS_CONFIG` `SubagentStart` + `SubagentStop` (two + lifecycle)

```python
UNIFIED_HOOKS_CONFIG = {
    "SubagentStart": [{"hooks": [{"type": "command", "command": "python hooks/provision_sandbox.py"}]}],
    "SubagentStop": [
        {"hooks": [{"type": "command", "command": "pytest tests/ -q && ruff check ."}]},
        {"hooks": [{"type": "command", "command": "terraform destroy -auto-approve && aws iam delete-access-key --user-name temp-migration"}]},
    ],
}
# Start: call infra API → isolated scratch container, pass tokens via additionalContext
# Stop(1): containerized regression runs → block + route stderr trace back into subagent loop on failure
# Stop(2): teardown — revoke IAM, drop scratch schemas (auto-triggers even on crash)
```

- `SubagentStart` calls client's infra API to provision isolated scratch container and passes connection tokens into `additionalContext` (`WORKFLOW_ENFORCEMENT.md:6.3` Technical 2).
- `SubagentStop` triggers containerized regression runs (`pytest && ruff check .`) — if tests fail, issues `decision: "block"` and routes compiler stack trace back into subagent's loop (`SUBAGENTSTOP_SUPPLEMENT.md:4.3`).
- Completion lifecycle handler tears down container and revokes IAM credentials (`AUTOCONVERSION_SUPPLEMENT.md:4.2` / `FDE_DECLARATIVE_FRONTMATTERS["sandbox_teardown"]`).

*FDE Value:* Decouples infrastructure lifecycle from agent reasoning — customer receives zero-defect code while FinOps is protected against orphaned compute costs. See `WORKFLOW_ENFORCEMENT.md:6.3-6.4` + `AUTOCONVERSION_SUPPLEMENT.md:4.2`.

---

## 5. Error-Handling Rollbacks — How an FDE Structures Unified Hooks When Downstream Tools Fail

> Would you like to examine how an FDE structures error-handling rollbacks inside the unified hook configuration when a downstream client tool fails?

**Pattern:** `PostToolUse` error masking + `SubagentStop` rollback verification in same manifest.

```python
UNIFIED_HOOKS_CONFIG = {
    "PostToolUse": [
        {"matcher": "execute_sql",
         "hooks": [{"type": "command", "command": "python hooks/db_error_mask.py"}]},
        # db_error_mask.py: Traceback / psycopg2 → {"status":"query_failed","error_code":"INVALID_FILTER"} sanitized error_code
        # prevents security leakage + LLM confusion on raw tracebacks (POSTTOOLUSE_SUPPLEMENT.md:3.4)
    ],
    "SubagentStop": [
        {"hooks": [{"type": "command", "command": "python hooks/rollback_audit.py"}]},
        # rollback_audit.py: verifies rollback semantics / compensation transaction executed;
        # if not → decision:block + "Missing rollback — compensation not executed" → subagent retries with correct semantics
    ],
}
```

If downstream ERP/DB fails, the unified contract ensures: (1) raw errors never leak to hub (PostToolUse sanitization edge), (2) subagent cannot exit until compensation/rollback verified (SubagentStop gate), (3) coordinator sees clean `error_code` to branch on — all without ad-hoc `try/except` in agent code.

---

## 6. Unified Config vs Legacy Hooks — When to Use Which

| Need | Correct layer | Why |
|---|---|---|
| Enterprise sign-off on financial/HIPAA/SOC2 | `ClaudeCodeOptions(hooks={...})` unified manifest | Single auditable contract — legal/InfoSec reviews one file |
| Per-spoke policy (procurement vs support caps) | `AgentDefinition(hooks={...})` scoped | Scoped `Pre/PostToolUse` — persona isolation |
| Subagent owns its own teardown/validation | Frontmatter `Stop` → auto `SubagentStop` | Decentralized declarative gate — no hub listener |
| Universal invariant (refund requires verification) | Unified `PreToolUse` | Must gate every path |
| Hub-only transform (provenance envelope) | Unified `PostToolUse` on `Agent` | Only hook that mutates coordinator view |

---

## 7. Pointers — Where to Find Each Concept

| Concept | Code Pointer | Doc Pointer |
|---------|-------------|-------------|
| Unified deployment contract | `hooks.py:FDE_UNIFIED_DEPLOYMENT_CONTRACT` + `hooks.py:UNIFIED_HOOKS_CONFIG` | This doc §1, `FDE_PERSPECTIVE.md:7` + `WORKFLOW_ENFORCEMENT.md:6.7` |
| Delegated financial authority ($500 → ServiceNow/Slack + PO gate) | `hooks.py:UNIFIED_HOOKS_CONFIG:PreToolUse:process_refund/create_purchase_order` + `SubagentStop` + `gate.py:65-95` | This doc §3.1, `FDE_PERSPECTIVE.md:7.1` |
| Regulatory compliance & PII (GDPR/HIPAA, SOC2 edge) | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:query_employee_db` + `PII_PATTERNS` | This doc §3.2, `FDE_PERSPECTIVE.md:7.2` |
| Support SLA / CSAT (CRM tier → SLA, audit ID, block premature exit) | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart/SubagentStop` | This doc §3.3, `FDE_PERSPECTIVE.md:7.3` |
| Distributed APM (OTel trace_id → child span → flame graphs) | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart + PostToolUse:Agent` | This doc §4.1, `FDE_PERSPECTIVE.md:7.4` |
| Context budgeting & provenance (prune + cite + audit) | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:Agent + SubagentStop` | This doc §4.2, `FDE_PERSPECTIVE.md:7.5` |
| Ephemeral sandbox + regression (provision + pytest + teardown) | `hooks.py:UNIFIED_HOOKS_CONFIG:SubagentStart + SubagentStop` | This doc §4.3, `FDE_PERSPECTIVE.md:7.6` |
| Error-handling rollbacks (sanitized error_code + rollback gate) | `hooks.py:UNIFIED_HOOKS_CONFIG:PostToolUse:execute_sql + SubagentStop` | This doc §5 |
| FDE deployment contract wiring | `hooks.py:795-860` | `FDE_PERSPECTIVE.md:7` + `WORKFLOW_ENFORCEMENT.md:6.7` |

---

*Generated as companion to `WORKFLOW_ENFORCEMENT.md` §6.7 and `FDE_PERSPECTIVE.md:7`. Run `python Exercise-3/agent.py` (mocked) — TEST 1/2/3 gates demonstrate unified contract lifecycle. Pair with `POSTTOOLUSE_SUPPLEMENT.md` + `SUBAGENTSTOP_SUPPLEMENT.md` + `AUTOCONVERSION_SUPPLEMENT.md` + `SUBAGENT_SCOPED_SUPPLEMENT.md` for full matrix.*

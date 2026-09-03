# Stop → SubagentStop Auto-Conversion — FDE Decentralized Declarative Policy (Supplement)

> **Companion to** `WORKFLOW_ENFORCEMENT.md` §6.6 + `hooks.py:642-760` (`AUTO_CONVERSION_DOC` + `FDE_DECLARATIVE_FRONTMATTERS`) + `FDE_PERSPECTIVE.md:6` + `SUBAGENTSTOP_SUPPLEMENT.md`
> **Focus:** Enterprise deployment problem — monolithic coordinator scripts vs self-contained, auditable subagent manifests where `Stop` in frontmatter auto-converts to `SubagentStop` at runtime.

---

## 1. Core Definition — What Auto-Conversion Is

When a subagent's `AgentDefinition` frontmatter declares a `Stop` hook, the runtime **automatically converts** it to a `SubagentStop` event. The coordinator maintains **no custom exit listener**.

```yaml
# Subagent frontmatter (declarative manifest)
---
description: "Procurement delegated authority — SAP/Coupa"
prompt: "You draft purchase orders..."
tools: [create_purchase_order, query_catalog]
hooks:
  Stop:
    - hooks: [{type: command, command: "python hooks/procurement_authority_gate.py --threshold 10000"}]
---
```

```
Subagent agentic loop:  tool_use → execute → tool_result → … → end_turn
                                    │
                      ┌─────────────▼──────────────┐
                      │ Runtime intercepts end_turn│
                      │ Stop (frontmatter) →       │
                      │ SubagentStop at runtime    │
                      │ allow → return to hub      │
                      │ block+reason → re-enter    │
                      │ isolated loop              │
                      └────────────────────────────┘
         Coordinator sees result only after gate passes — never polluted by broken attempts.
```

- **Declares:** `hooks.Stop` in frontmatter — `hooks.py:656-668` (`AUTO_CONVERSION_DOC`)
- **Fires as:** `SubagentStop` with `{"subagent_id","final_message","output"}` — `hooks.py:120-260`
- **Returns:** `{"decision":"allow"}` or `{"decision":"block","reason":"…"}` — `reason` injected into subagent's isolated loop; coordinator unpolluted.
- **Why FDE cares:** Packages **persona + allowed tools + completion gates** into a single auditable manifest. No monolithic coordinator script; policy travels with the spoke (`hooks.py:FDE_DECLARATIVE_FRONTMATTERS`).

Exam trap: `Stop` in **coordinator** is `Stop`; `Stop` in **subagent frontmatter** auto-converts to `SubagentStop`. `SubagentStart` is observational only; `PreToolUse` on `Agent/Task` blocks spawning.

---

## 2. FDE Problem — Decentralized, Declarative Policy Enforcement

**Monolithic anti-pattern FDEs avoid:**

```python
# Coordinator script maintaining exit listeners for dozens of subagents — messy, un-auditable
def coordinator_on_subagent_done(subagent_id, output):
    if subagent_id.startswith("procurement"):
        check_procurement_authority(output)
    elif subagent_id.startswith("legal"):
        check_redline(output)
    # … 20 more branches — coupling, drift, audit nightmare
```

**Declarative FDE pattern:**

Each subagent is a self-contained deployment unit. The CFO / legal / security audit team reviews a single frontmatter YAML, not coordinator code. The runtime enforces deterministically when `end_turn` signals — before control returns to hub.

Benefit: deterministic exception — takes authority away from Claude's model discretion during high-risk operations (financial, legal, infra).

---

## 3. Three Business Real-World Use Cases (FDE Enterprise View)

### 3.1 Enterprise Procurement Delegated Authority Gating (SAP/Coupa)

*The FDE Problem:* CFOs and security audit teams will not approve autonomous procurement bots if an LLM can trigger financial commitments beyond policy limits on its own judgment.

*FDE Implementation:* Threshold declared directly in procurement subagent's frontmatter as `Stop` hook (`hooks.py:FDE_DECLARATIVE_FRONTMATTERS["procurement_delegated_authority"]`):

```yaml
hooks:
  Stop:
    - hooks: [{type: command, command: "python hooks/procurement_authority_gate.py --threshold 10000"}]
```

```python
# procurement_authority_gate.py — auto-converted SubagentStop
def handle_subagent_stop(payload):
    order_total = payload.get("output", {}).get("total", 0)
    if order_total > 10000:
        return {"decision": "block",
                "reason": "PO exceeds $10,000 delegated authority — routing to ServiceNow/PagerDuty approval queue."}
    return {"decision": "allow"}
```

When subagent attempts to finish drafting the PO, runtime executes check as `SubagentStop` gate.

*FDE Value:* Enforces deterministic exception — if PO > $10,000, hook returns `decision: "block"`, routing payload to ServiceNow/PagerDuty before coordinator ever processes the order. Takes authority away from model discretion.

### 3.2 Legal Operations & Contract Redline Verification

*The FDE Problem:* Corporate legal cannot risk automated assistant returning contracts with missing indemnification caps or overlooked liability terms.

*FDE Implementation:* Declarative `Stop` regex/AST validation hook in legal subagent's frontmatter (`hooks.py:FDE_DECLARATIVE_FRONTMATTERS["legal_redline_verification"]`):

```yaml
hooks:
  Stop:
    - hooks: [{type: command, command: "python hooks/legal_redline_gate.py --check indemnification,liability_cap,termination"}]
```

```python
# legal_redline_gate.py — auto-converted SubagentStop
MANDATORY = ["indemnification", "liability cap", "limitation of liability"]
def handle_subagent_stop(payload):
    text = str(payload.get("output") or "").lower()
    missing = [c for c in MANDATORY if c not in text]
    if missing:
        return {"decision": "block",
                "reason": f"Missing risk protections: {missing} — review required sections before completion."}
    return {"decision": "allow"}
```

Upon attempted exit, hook scans draft redline for mandatory clauses.

*FDE Value:* Protects legal operations from silent omissions — auto-converted `SubagentStop` rejects termination and feeds missing clause requirements back into subagent's prompt payload, forcing autonomous revision within isolated loop before bubbling to coordinator.

### 3.3 Enterprise Support Process Compliance (CRM Audit IDs & CSAT)

*The FDE Problem:* Support agents that close tickets without logging mandatory CRM audit records corrupt telemetry and violate SLA reporting.

*FDE Implementation:* Frontmatter `Stop` runs API check vs Zendesk/Salesforce (`hooks.py:FDE_DECLARATIVE_FRONTMATTERS["support_crm_compliance"]`):

```yaml
hooks:
  Stop:
    - hooks: [{type: command, command: "python hooks/crm_audit_gate.py --check audit_id,resolution_tags"}]
```

```python
# crm_audit_gate.py — auto-converted SubagentStop
def handle_subagent_stop(payload):
    data = payload.get("output") or {}
    if not data.get("audit_id") or not data.get("resolution_tags"):
        return {"decision": "block",
                "reason": "Missing CRM audit_id / resolution_tags — verify Zendesk/Salesforce logging before closing."}
    # Optional live API verification: GET /api/tickets/{id} → 200 ?
    return {"decision": "allow"}
```

*FDE Value:* Guarantees business process continuity — if subagent forgets audit step, completion blocked with deterministic error, keeping customer resolution metrics intact without manager auditing.

---

## 4. Three Highly Technical Real-World Use Cases (FDE Production View)

### 4.1 Sandboxed Git Pre-Commit & Unit Test Gating

*The FDE Problem:* In migration/code-generation engagements, LLM frequently reports "task completed" despite syntax errors or failing regressions.

*FDE Implementation:* Shell-level `Stop` command hook declared directly in coding subagent's Markdown frontmatter (`hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandboxed_codegen_gate"]`):

```yaml
hooks:
  Stop:
    - hooks: [{type: command, command: "pytest tests/ -q && ruff check ."}]
```

Runtime runs hook in container sandbox provisioned via `SubagentStart` (ephemeral Docker). Non-zero exit → `decision: "block"` with `stderr` trace.

*FDE Value:* Zero-defect deliveries at sandbox perimeter — if tests fail, hook blocks termination, captures `stderr`, feeds stack trace into subagent's message array. Coordinator remains unpolluted by broken intermediate iterations.

```python
# Equivalent Python handler (hooks.py:120 sandboxed_codegen branch)
import subprocess
def handle_subagent_stop(payload):
    result = subprocess.run(["pytest", "-q"], capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        return {"decision": "block", "reason": f"Tests failed — fix before completion:\n{result.stderr[-1500:]}"}
    return {"decision": "allow"}
```

### 4.2 Ephemeral Sandbox Tear-Down & Secret Revocation (Cloud FinOps)

*The FDE Problem:* Autonomous ETL/infrastructure subagents provision scratch staging schemas and short-lived AWS IAM tokens that become expensive, orphaned vulnerabilities if left running.

*FDE Implementation:* Subagent's frontmatter registers cleanup `Stop` hook (`hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandbox_teardown"]`):

```yaml
hooks:
  Stop:
    - hooks: [{type: command, command: "terraform destroy -auto-approve && aws iam delete-access-key --user-name temp-etl"}]
```

*FDE Value:* Infrastructure hygiene + SOC2 compliance — even if subagent hits error or crashes downstream, cleanup lifecycle auto-triggers on completion to revoke tokens and drop scratch tables, decoupling teardown from coordinator logic.

### 4.3 Strict Output JSON Schema & Metadata Provenance Enforcement

*The FDE Problem:* Extracting document data into relational DBs — LLMs can subtly alter JSON field casing or drop citation URLs, causing attribution failures and parser crashes.

*FDE Implementation:* Pydantic/JSON-schema validator embedded in frontmatter `Stop` hook (`hooks.py:FDE_DECLARATIVE_FRONTMATTERS["schema_provenance_gate"]`):

```yaml
hooks:
  Stop:
    - hooks: [{type: command, command: "python hooks/validate_schema_provenance.py --schema Finding --require source_url,page_number"}]
```

```python
# validate_schema_provenance.py — auto-converted SubagentStop
import json, jsonschema
SCHEMA = {"type":"object","required":["userId","amount"],"properties":{"userId":{"type":"string"}}}
def handle_subagent_stop(payload):
    data = payload.get("output")
    try:
        jsonschema.validate(data, SCHEMA)
        for i,f in enumerate(data.get("findings", [])):
            if not f.get("source_url"):
                return {"decision":"block","reason":f"Provenance missing on finding {i}: source_url required."}
    except Exception as e:
        return {"decision":"block","reason":f"Schema validation failed — {e} (e.g., user_id vs userId casing)"}
    return {"decision":"allow"}
```

*FDE Value:* End-to-end data integrity before handoff — if output fails validation, auto-converted `SubagentStop` halts exit, feeding exact schema traceback back to subagent so it fixes serialization before coordinator resumes aggregation. Complements `PostToolUse` metadata injection (`POSTTOOLUSE_SUPPLEMENT.md:3.1`) — `PostToolUse` injects for coordinator view, `SubagentStop` blocks until spoke fixes itself.

---

## 5. Chaining Multiple Validations in a Single Stop Hook — Frontmatter YAML

FDE can chain commands inside one `Stop` hook; each non-zero exit or `decision:block` halts exit and aggregates reasons.

```yaml
# Chained validations — hooks.py:FDE_DECLARATIVE_FRONTMATTERS["chained_validations"]
hooks:
  Stop:
    - hooks:
        - {type: command, command: "python hooks/validate_schema.py"}
        - {type: command, command: "python hooks/check_audit_id.py"}
        - {type: command, command: "pytest tests/ -q"}
```

```python
# Coordinator SDK — no exit listener needed
ClaudeCodeOptions(
    agents={
        "procurement_subagent": AgentDefinition(
            description="Procurement — SAP/Coupa $10k gate",
            prompt="You draft POs...",
            tools=["create_purchase_order"],
            hooks={"Stop": [{"hooks": [{"type":"command","command":"python hooks/procurement_authority_gate.py"}]}]}
            # ↑ Stop auto-converts to SubagentStop at runtime
        )
    }
)
```

Would you like to examine chaining? Above is the exact syntax — `Stop` in subagent frontmatter with `hooks: [{type: command,…}]` array; runtime aggregates `decision:block` + `reason`.

---

## 6. Auto-Conversion vs Adjacent Patterns

| Need | Correct construct | Why not the other |
|------|-------------------|-------------------|
| Subagent owns its completion validation (audit ID, schema, tests) | **Frontmatter `Stop` → auto `SubagentStop`** | Coordinator `SubagentStop` couples policy to hub — violates decentralization |
| Coordinator owns global invariant (refund requires verification) | Coordinator `PreToolUse` on `process_refund` | Frontmatter scope would leave gaps across spokes |
| Transform coordinator view of subagent return | `PostToolUse` on `Agent` with `updatedToolOutput` | `SubagentStop` cannot mutate output |
| Per-spoke tool policy (SQL read-only, $500 cap) | Subagent-scoped `Pre/PostToolUse` | `Stop` fires at exit, not per tool call |
| Inject trace/context at birth | `SubagentStart` with `additionalContext` | `Stop` fires at end, not start |

---

## 7. Pointers — Where to Find Each Concept

| Concept | Code Pointer | Doc Pointer |
|---------|-------------|-------------|
| Auto-conversion definition | `hooks.py:642-670` `AUTO_CONVERSION_DOC` | This doc §1, `WORKFLOW_ENFORCEMENT.md:6.6` |
| FDE declarative manifests (6) | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS` | This doc §3-4, `FDE_PERSPECTIVE.md:6` |
| Procurement $10k delegated authority (SAP/Coupa → ServiceNow) | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["procurement_delegated_authority"]` | This doc §3.1, `FDE_PERSPECTIVE.md:6.1` |
| Legal redline verification (AST/regex) | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["legal_redline_verification"]` | This doc §3.2, `FDE_PERSPECTIVE.md:6.2` |
| Support CRM audit (Zendesk/Salesforce) | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["support_crm_compliance"]` | This doc §3.3, `FDE_PERSPECTIVE.md:6.3` |
| Sandboxed pytest/ruff gate | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandboxed_codegen_gate"]` | This doc §4.1, `FDE_PERSPECTIVE.md:6.4` |
| Sandbox tear-down & secret revocation | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["sandbox_teardown"]` | This doc §4.2, `FDE_PERSPECTIVE.md:6.5` |
| JSON schema & provenance (Pydantic) | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["schema_provenance_gate"]` | This doc §4.3, `FDE_PERSPECTIVE.md:6.6` |
| Chained validations YAML | `hooks.py:FDE_DECLARATIVE_FRONTMATTERS["chained_validations"]` | This doc §5, `FDE_PERSPECTIVE.md:6.7` |
| Unified config | `hooks.py:UNIFIED_HOOKS_CONFIG` | `WORKFLOW_ENFORCEMENT.md:6` |
| Lifecycle (end_turn → gate → allow/block → re-enter) | `hooks.py:120-260` `handle_subagent_stop` | This doc §1, `SUBAGENTSTOP_SUPPLEMENT.md:2` |

---

*Generated as companion to `WORKFLOW_ENFORCEMENT.md` §6.6 and `FDE_PERSPECTIVE.md:6`. Run `python Exercise-3/agent.py` (mocked) — TEST 2/3 SubagentStop gates demonstrate auto-converted validation; extend frontmatter `Stop` with `pytest`/`validate_schema.py` for production. Pair with `SUBAGENTSTOP_SUPPLEMENT.md` (6 QA gates) + `SUBAGENT_SCOPED_SUPPLEMENT.md` (6 scoped RBAC) + `POSTTOOLUSE_SUPPLEMENT.md` (transforms).*

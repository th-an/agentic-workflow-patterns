# SubagentStop Hook — Completion Gate, Business & Technical Patterns (Supplement)

> **Companion to** `WORKFLOW_ENFORCEMENT.md` §6.4 and `hooks.py:120-260` · **Focus:** `SubagentStop` as a deterministic completion gate (`decision: "block"` + `reason` → forces loop re-entry), strictly **not** an output transformer.

---

## 1. Core Definition

A `SubagentStop` hook acts as a completion gate: it evaluates a subagent's proposed termination and can **reject** it (`decision: "block"` + `reason`), which forces the subagent back into its loop to correct deficiencies rather than returning incomplete work to the coordinator. Importantly, it **does not** mutate or transform the output payload itself — that is `PostToolUse` with `updatedToolOutput` (`Exercise-3/hooks.py:202-310`, `WORKFLOW_ENFORCEMENT.md:6.2`).

- **Receives:** `{"subagent_id","final_message","output"}` — `hooks.py:120`
- **Returns:** `{"decision":"allow"}` (gate passes) or `{"decision":"block","reason":"…"}` (sends subagent back) — `hooks.py:120-260`
- **Fires on:** `stop_reason: "end_turn"` inside the subagent (`Exercise-1/agent_loop.py:112-116` authoritative loop-control analogue).
- **Does NOT return** `updatedToolOutput` — output mutation belongs to `PostToolUse` on `Agent`/`Task` (`POSTTOOLUSE_SUPPLEMENT.md:1`).

```
Subagent loop:  tool_use → execute → tool_result → … → end_turn
                                   │
                     ┌─────────────▼──────────────┐
                     │ SubagentStop hook gate     │
                     │ allow → return to coord.   │
                     │ block+reason → re-enter    │
                     │ loop with reason injected  │
                     └────────────────────────────┘
```

Exam trap: `SubagentStart` is observational only (`hooks.py:83-117`); `SubagentStop` gates **completion**, not spawning; `PreToolUse` gates **spawning** on `Agent`/`Task` (`hooks.py:154-186`); `PostToolUse` transforms **output** (`hooks.py:202-310`).

---

## 2. How the Gate Works — Lifecycle

1. Subagent emits `stop_reason: "end_turn"` with `final_message` / `output`.
2. SDK invokes `handle_subagent_stop({"subagent_id","final_message","output"})` **before** marking done.
3. Hook inspects payload deterministically (string match, `HandoffSummary.is_complete()` at `handoff.py:36-55`, `jsonschema`/`Pydantic` validation, provenance check, `pytest` run).
4. If missing/invalid → `{"decision":"block","reason":"<exact missing clause/schema error/test trace>"}` — `reason` is injected into subagent's context; subagent re-enters loop.
5. Subagent fixes gap, re-attempts `end_turn` → hook re-evaluates → `allow`.

Deterministic QA without prompt reliance — same spectrum as `gate.py:171-184` (92% prompt vs 100% programmatic).

---

## 3. Three Business Real-World Use Cases

### 3.1 Financial Compliance & Regulatory Disclosure Validation

*The Scenario:* In an automated lending or advisory workflow, a financial analysis subagent prepares an investment assessment or credit memo for the coordinator to deliver to a client. Delivering without jurisdictional disclaimers creates regulatory exposure.

*Hook Mechanism:* When the subagent attempts to finish (`stop_reason: "end_turn"`), `SubagentStop` (`hooks.py:120-260`) inspects `output` text for mandatory disclaimers (e.g., `APR`, `SEC Rule 206`, `risk warning`, `past performance not indicative`).

```python
# hooks.py:120 — financial disclosure gate
REQUIRED_DISCLOSURES = ["APR", "risk warning", "SEC Rule"]
def handle_subagent_stop(payload):
    text = str(payload.get("output") or payload.get("final_message") or "")
    if "investment assessment" in text.lower() or "credit memo" in text.lower():
        missing = [d for d in REQUIRED_DISCLOSURES if d.lower() not in text.lower()]
        if missing:
            return {"decision": "block",
                    "reason": f"Missing mandatory disclosure(s): {', '.join(missing)} — e.g., 'Missing mandatory SEC Rule 206 disclosure'. Re-append compliance language before completion."}
    return {"decision": "allow"}
```

*Business Value:* If the required legal disclosure is missing, the hook executes `decision: "block"` with the reason `"Missing mandatory SEC Rule 206 disclosure"`. The subagent is sent back to re-append the necessary compliance language, eliminating regulatory exposure without human intervention.

### 3.2 Contract Review & SLAs Completeness Gate

*The Scenario:* A procurement subagent analyzes vendor Master Services Agreements (MSAs) to extract terms such as liability caps, payment windows, and SLA indemnities. Downstream legal sign-off depends on completeness.

*Hook Mechanism:* `SubagentStop` checks whether all contract clauses mandated by company procurement policy were evaluated (`liability cap`, `payment terms`, `SLA`, `indemnification`, `termination`).

```python
# hooks.py:120 — procurement completeness gate
REQUIRED_CLAUSES = ["liability cap", "payment", "sla", "indemnification", "termination"]
def handle_subagent_stop(payload):
    text = str(payload.get("output") or "").lower()
    if "msa" in text or "master services" in text or "contract" in text:
        missing = [c for c in REQUIRED_CLAUSES if c not in text]
        if missing:
            return {"decision": "block",
                    "reason": f"Missing clause assessment: {', '.join(missing)} — e.g., 'Missing indemnification clause assessment; review section 12 before completion'."}
    return {"decision": "allow"}
```

*Business Value:* If the subagent attempts to exit while omitting analysis on critical terms (e.g., indemnity limitations), the hook blocks completion and returns: `"Missing indemnification clause assessment; review section 12 before completion"`. No incomplete contracts pass downstream to legal sign-off.

### 3.3 Enterprise Customer Support Ticket Resolution Verification

*The Scenario:* A Tier-2 technical support subagent handles account remediation and attempts to mark a customer support ticket resolved. Premature closure directly impacts CSAT.

*Hook Mechanism:* `SubagentStop` intercepts completion and cross-checks the response against open customer inquiry items (e.g., `billing dispute` + `password reset` from `agent.py:184-190` multi-concern pattern).

```python
# hooks.py:120 — ticket completeness gate
def handle_subagent_stop(payload):
    text = str(payload.get("output") or "").lower()
    # Derive open inquiries from handoff-style concerns or text markers
    output_dict = payload.get("output") if isinstance(payload.get("output"), dict) else {}
    inquiries = output_dict.get("concerns") or []  # handoff.py:33
    if inquiries:
        unaddressed = [c["concern"] for c in inquiries if c.get("status") not in ("resolved","verified, ready to apply","verified, gate passed")]
        if unaddressed:
            return {"decision": "block",
                    "reason": f"Ticket has {len(inquiries)} inquiries; unaddressed: {', '.join(unaddressed)} — e.g., 'Customer had 2 inquiries; you addressed billing but missed password reset.'"}
    return {"decision": "allow"}
```

*Business Value:* If an inquiry remains unaddressed, the hook blocks: `"Customer had 2 inquiries; you addressed billing but missed password reset."` This prevents premature ticket closure and safeguards CSAT metrics — same decomposition principle as `agent.py:175-278` `concerns.length == 3` verification.

---

## 4. Three Highly Technical Real-World Use Cases

### 4.1 Strict Output JSON Schema & Deterministic Key Validation

*The Scenario:* A coordinator relies on a subagent to extract semi-structured text into machine-readable JSON for DB insertion or downstream API consumption. Key casing or missing non-nullable fields would break the pipeline.

*Hook Mechanism:* The `SubagentStop` hook executes a fast, deterministic JSON schema validator (e.g., Pydantic or `jsonschema`) over the subagent's final output content block (`hooks.py:120-260`).

```python
# hooks.py:120 — JSON schema gate (Pydantic/jsonschema analogue)
import json
REQUIRED_KEYS = {"userId", "amount", "status"}  # note camelCase — not user_id
def handle_subagent_stop(payload):
    output = payload.get("output")
    if isinstance(output, dict) or (isinstance(output, str) and output.strip().startswith("{")):
        try:
            data = output if isinstance(output, dict) else json.loads(output)
            if isinstance(data, dict) and any(k in str(data) for k in ("userId","user_id","amount")):
                missing = REQUIRED_KEYS - set(data.keys())
                if missing:
                    return {"decision": "block",
                            "reason": f"Schema validation failed — missing keys: {missing} (e.g., 'user_id' instead of 'userId' casing error). Fix JSON structure before completion."}
                wrong_casing = [k for k in data if k == "user_id"]
                if wrong_casing:
                    return {"decision": "block",
                            "reason": "Schema validation failed — key 'user_id' should be 'userId' (camelCase). Correct casing."}
        except Exception as e:
            return {"decision": "block", "reason": f"Invalid JSON output: {e}"}
    return {"decision": "allow"}
```

*Technical Value:* If the subagent hallucinated key casing (e.g., `user_id` instead of `userId`) or omitted a non-nullable field, the hook blocks termination with `decision: "block"` and returns the exact schema validation error traceback. Subagent re-enters loop and corrects JSON before handing control back — tested same way `handoff.py:36-55` `is_complete()` gates 5 fields.

### 4.2 Source Attribution & Provenance Field Enforcement

*The Scenario:* A research subagent conducts document discovery and web searches, producing claims that downstream synthesis agents must cite (`Exercise-2/models.py` `Finding` → `SynthesisReport.verify_attribution()`).

*Hook Mechanism:* `SubagentStop` inspects `output` to ensure every claim contains provenance metadata (`source_url`, `page_number`, `document_name`). This complements `PostToolUse` metadata structuring (`POSTTOOLUSE_SUPPLEMENT.md:3.1`) — `PostToolUse` *injects* missing metadata into coordinator view, `SubagentStop` *blocks completion* until the subagent itself includes it.

```python
# hooks.py:120 — provenance gate (mirrors Exercise-2 TEST_LOGS.md:118-126 attribution failure)
def handle_subagent_stop(payload):
    output = payload.get("output") or {}
    findings = output.get("findings") if isinstance(output, dict) else None
    if isinstance(findings, list) and findings:
        for i, f in enumerate(findings):
            if isinstance(f, dict):
                if not f.get("source_url") or not f.get("document_name"):
                    return {"decision": "block",
                            "reason": f"Provenance missing on finding {i} ('{f.get('claim','')[:50]}'): source_url/document_name required. Re-query sources and include exact URLs before completion."}
                if f.get("source_url","").startswith("file://") and f.get("page_number") is None:
                    return {"decision": "block",
                            "reason": f"Provenance incomplete on finding {i}: file-sourced claim requires page_number (got null). Include page_number."}
    return {"decision": "allow"}
```

*Technical Value:* Prevents downstream attribution failure where synthesis agents produce unsourced claims due to missing metadata (reproduced as 8 errors when stripped: `Exercise-2/TEST_LOGS.md:118-126`). If metadata objects are missing from findings array, hook blocks completion and prompts re-query with exact URLs.

### 4.3 Test Suite Pass Verification in Automated Code Generation

*The Scenario:* A coding subagent edits an internal service repository and attempts to signal completion after modifying source files (`agent_loop.py`-style codegen loop).

*Hook Mechanism:* Upon `end_turn`, `SubagentStop` executes the local unit test suite (`pytest` / `npm test`) against the modified codebase in the execution sandbox (ephemeral sandbox from `WORKFLOW_ENFORCEMENT.md:6.3` `SubagentStart` Technical 2).

```python
# hooks.py:120 — test-gate pattern (sandbox execution)
import subprocess
def handle_subagent_stop(payload):
    text = str(payload.get("output") or payload.get("final_message") or "").lower()
    if any(k in text for k in ("edited","modified","refactored","fix","patch","commit")):
        # Run tests in sandbox — stubbed here; production calls ephemeral container endpoint
        result = subprocess.run(["pytest", "-q"], capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            return {"decision": "block",
                    "reason": f"Tests failed — fix before completion:\n{result.stdout[-1500:]}\n{result.stderr[-1500:]} — coverage below threshold or failing assertions. Debug and re-run."}
        # Optional coverage gate
        if "coverage" in text or True:  # enforce for all code changes
            cov_result = subprocess.run(["coverage","report","--fail-under=80"], capture_output=True, text=True)
            if cov_result.returncode != 0:
                return {"decision": "block",
                        "reason": f"Coverage below 80% threshold:\n{cov_result.stdout[-1000:]} — add tests before completion."}
    return {"decision": "allow"}
```

*Technical Value:* If unit tests fail or coverage dips below configured threshold, the hook blocks termination (`decision: "block"`) and feeds stderr failure traces back into subagent's context. Subagent remains active to debug and repair until tests pass cleanly — deterministic `pytest` gate, not prompt instruction to "make sure tests pass".

---

## 5. SubagentStop vs Adjacent Hooks — When to Use Which

| Need | Correct hook | Why not the other |
|---|---|---|
| **Block completion until output is valid** | `SubagentStop` `decision:block+reason` | `PostToolUse` cannot block — only transforms via `updatedToolOutput` |
| **Transform output before coordinator sees it** | `PostToolUse` `updatedToolOutput` | `SubagentStop` does NOT mutate payload (this doc §1) |
| **Block subagent spawning** | `PreToolUse` on `Agent`/`Task` `decision:block` | `SubagentStart` is observational only, cannot block |
| **Inject context into subagent at spawn** | `SubagentStart` `additionalContext` | `PreToolUse` blocks; `SubagentStop` fires at end, not start |
| **Per-subagent policy (e.g., billing cap $500)** | Subagent-scoped `PreToolUse` in `AgentDefinition` frontmatter | Coordinator hooks apply globally |

See `WORKFLOW_ENFORCEMENT.md:6` hook table and `CODE_MAPPING_POINTER.md:6` for file:line pointers.

---

## 6. End-to-End Flow — Handoff Example with SubagentStop Gate

```python
# Coordinator spawns support subagent with 3 concerns (agent.py:184-190)
# Subagent attempts end_turn with incomplete handoff (missing recommended_action)
payload = {"subagent_id": "sub_multi_1", "output": {
    "customer_id": "CUST-1001",
    "conversation_summary": "…",
    "root_cause_analysis": "…",
    "refund_amount": 199.99,
    # "recommended_action": missing!
}}
handle_subagent_stop(payload)
# → {"decision":"block","reason":"Handoff missing required fields (customer_id, recommended_action). Please complete all 5 fields before finishing."}
# Subagent re-enters loop, appends recommended_action, re-attempts end_turn
# → {"decision":"allow"} — now returns HandoffSummary to coordinator
# Coordinator verifies: is_complete() at handoff.py:36-55 passes, concerns.length==3 at agent.py:256
```

 Same refinement loop applies to SEC disclosure (§3.1), MSA clause (§3.2), ticket inquiry (§3.3), JSON schema (§4.1), provenance (§4.2), and test suite (§4.3) — only the predicate changes.

---

## 7. Pointers — Where to Find Each Concept

| Concept | Pointer | Note |
|---|---|---|
| Core definition (block+reason, no mutation) | `hooks.py:120-260` · `WORKFLOW_ENFORCEMENT.md:6.4` · This doc §1 | `decision:block` forces loop re-entry |
| Financial disclosure gate | `hooks.py:120-260` (APR/SEC Rule 206 branch) · This doc §3.1 | SEC Rule 206, APR, risk warning |
| Contract/MSA completeness | `hooks.py:120-260` (REQUIRED_CLAUSES) · This doc §3.2 | liability cap, indemnification §12 |
| Ticket resolution verification | `hooks.py:120-260` (concerns status check) · This doc §3.3 · `handoff.py:33` | 2 inquiries → billing + password reset |
| JSON schema / key casing | `hooks.py:120-260` (userId vs user_id) · This doc §4.1 | Pydantic/jsonschema analogue |
| Provenance enforcement | `hooks.py:120-260` (findings source_url/page_number) · This doc §4.2 · `Exercise-2/models.py` | 8 attribution errors when stripped |
| Test suite gate | `hooks.py:120-260` (pytest/coverage) · This doc §4.3 | `pytest -q` + `coverage --fail-under=80` |
| Hook vs hook decision table | This doc §5 · `WORKFLOW_ENFORCEMENT.md:6` | SubagentStop vs PostToolUse vs PreToolUse |
| Handoff is_complete validator | `handoff.py:36-55` · `hooks.py:120-260` | 5 fields + placeholder/len≥20/≥0 checks |
| Auto-conversion Stop→SubagentStop | `hooks.py:364-377` `AUTO_CONVERSION_DOC` | Subagent frontmatter `Stop:` → runtime `SubagentStop` |
| Unified config | `hooks.py:383-395` `UNIFIED_HOOKS_CONFIG` | `ClaudeCodeOptions(hooks={SubagentStop:…})` |

---

*Generated as supplement to `WORKFLOW_ENFORCEMENT.md` §6.4 (now expanded to 6 patterns, 743 lines) and `CODE_MAPPING_POINTER.md` §6d. Run `python Exercise-3/agent.py` (mocked) — TEST 2 `SubagentStop allows completion` and TEST 3 `concerns.length==3` demonstrate the gate. Pair with `POSTTOOLUSE_SUPPLEMENT.md` for the complementary `updatedToolOutput` transformation view.*

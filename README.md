# CCAR-F-Exercises - Claude Certified Foundations

| Exercise | Topic | Time |
|----------|-------|------|
| [Exercise-1](Exercise-1/) | Multi-Tool Agent Loop (Messages API) | 45 min |
| [Exercise-2](Exercise-2/) | Subagent Invocation and Context Passing — Structured Metadata | 50 min |
| [Exercise-3](Exercise-3/) | Workflow Enforcement and Handoff — Prerequisite Gate for Financial Operations | 60 min |

## Exercise 1 — Multi-Tool Agent Loop (45 min exercise) — demonstrates the agentic loop lifecycle with Claude Messages API.

## What you'll learn
- Agentic loop lifecycle with Messages API
- Why `stop_reason` is the authoritative signal for loop control
- Handle `tool_use` and `end_turn` correctly
- Append tool results to conversation history for multi-turn execution
- Safety iteration caps vs primary stopping mechanisms

## Exercise Structure
- `Exercise-1/agent_loop.py` - Full agent loop with 2 tools (calculator + web_search stub)

## Tools
| Tool | Input | Description |
|------|-------|-------------|
| `calculator` | `expression: string` | Evaluates math expression |
| `web_search` | `query: string` | Stub returning mock results |

## Run
```bash
cd Exercise-1
python3 -m venv venv && source venv/bin/activate
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python agent_loop.py
```

Expected flow for `Search for population of France, then calculate 15%`:
```
Iter 1: stop_reason=tool_use -> web_search -> 68 million
Iter 2: stop_reason=tool_use -> calculator -> 10200000.0
Iter 3: stop_reason=end_turn -> final answer
```

## Model
`claude-haiku-4-5-20251001` (current as of 2026-08-29)

---

## Exercise 2 — Subagent Invocation and Context Passing (50 min)

Context Passing with Structured Metadata — demonstrates coordinator subagent spawning with Task/Agent hard gate, structured metadata preservation, and parallel invocation.

**What you'll learn**
- Why coordinator `allowedTools` must include `Task` (alias `Agent`) to spawn subagents
- How to define scoped subagents (`AgentDefinition` with `description`, `prompt`, `tools`)
- Structured metadata separating content (`claim`, `analysis`) from attribution (`source_url`, `document_name`, `page_number`, `confidence`)
- Why stripping metadata causes attribution failures in synthesis
- Parallel `Task` calls for independent subagents (latency = max, not sum)
- `fork_session` vs parallel Task invocation

**Structure**
- `Exercise-2/models.py` — `Finding` / `SynthesisReport` / JSON schema / `verify_attribution()`
- `Exercise-2/agents.py` — `WEB_SEARCH_AGENT`, `DOCUMENT_ANALYSIS_AGENT`, `SYNTHESIS_AGENT` (`AgentDefinition`)
- `Exercise-2/coordinator.py` — Coordinator with all 6 exam steps, parallel `asyncio.gather`, and verification
- `Exercise-2/documents/` — Sample docs for document analysis agent

**Run**
```bash
cd Exercise-2
python coordinator.py              # mocked demo (no API key)
pip install claude-code-sdk        # or claude-agent-sdk
export ANTHROPIC_API_KEY="sk-ant-..."
python coordinator.py --live       # live SDK mode
```

See [Exercise-2/README.md](Exercise-2/README.md) for full architecture, schemas, and verification details.

---

## Exercise 3 — Workflow Enforcement and Handoff (60 min)

Prerequisite Gate for Financial Operations — demonstrates deterministic enforcement (0% failure) vs prompt guidance (8% failure), structured handoff, multi-concern parallel handling, and all SDK hooks below Workflow Enforcement and Handoff.

**What you'll learn**
- Why financial operations require programmatic gates, not prompt instructions
- Prerequisite gate blocking `process_refund` until `get_customer` verified (PreToolUse)
- Testing bypass attempts — gate blocks even when model skips verification
- Structured handoff with 5 required fields (self-contained, no transcript access)
- Decomposing multi-concern requests (return + billing dispute + account update) and handling in parallel
- SDK hooks: PreToolUse, PostToolUse, SubagentStart, SubagentStop, subagent-scoped hooks, Stop→SubagentStop auto-conversion

**Structure**
- `Exercise-3/tools.py` — 3 tools (`get_customer`, `lookup_order`, `process_refund`) with JSON Schema `input_schema`
- `Exercise-3/gate.py` — `SessionState`, `gated_process_refund`, `pre_tool_use_gate_hook`, enforcement spectrum
- `Exercise-3/handoff.py` — `HandoffSummary` (5 fields + `is_complete()`), single & multi-concern examples
- `Exercise-3/hooks.py` — All hook handlers: PreToolUse, PostToolUse, SubagentStart, SubagentStop + scoped hooks (`SCOPED_*_HANDLERS`, 6 personas) + auto-conversion — see `Exercise-3/FDE_PERSPECTIVE.md` + `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md`
- `Exercise-3/agent.py` — Agent dispatcher, 3 mocked tests (gate bypass, handoff, multi-concern parallel) + live Messages API loop
- `Exercise-3/POSTTOOLUSE_SUPPLEMENT.md` — 6 PostToolUse patterns (metadata, pruning, PII, error masking, telemetry, hetero normalization)
- `Exercise-3/SUBAGENTSTOP_SUPPLEMENT.md` — 6 SubagentStop QA gates (SEC/MSA/ticket + schema/provenance/pytest)
- `Exercise-3/SUBAGENT_SCOPED_SUPPLEMENT.md` — 6 subagent-scoped least-privilege patterns (procurement vs support, NDA redlining, HR vs directory, SQL read-only vs migration, log compression, sandbox injection) + RBAC matrix
- `Exercise-3/AUTOCONVERSION_SUPPLEMENT.md` — 6 FDE declarative `Stop→SubagentStop` auto-conversion patterns (SAP/Coupa $10k, legal redline AST, CRM audit, pytest/ruff, sandbox teardown/SOC2, schema provenance) + chained YAML + decentralization principle
- `Exercise-3/UNIFIED_CONFIG_SUPPLEMENT.md` — **NEW** — Unified `ClaudeCodeOptions(hooks={...})` production deployment contract: 6 holistic lifecycle use cases (ERP $500 spend + PO gate, GDPR/HIPAA + EU residency, SLA/CSAT, OTel APM, context+provenance, sandbox+regression+teardown) + error rollback pattern
- `Exercise-3/FDE_PERSPECTIVE.md` — Forward Deployed Engineer deployment view: 7 hook categories as enterprise integration points (cost gating, HIPAA/context, OTel/tenant, QA, scoped RBAC, **Stop→SubagentStop auto-conversion** §6, **unified config contract** §7 production deployment) + end-to-end patterns

**Run**
```bash
cd Exercise-3
python agent.py                # mocked demo — 3 tests, no API key
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python agent.py --live         # live Messages API loop with real gate enforcement
```

See [Exercise-3/README.md](Exercise-3/README.md) for full architecture, hook semantics, and verification details.

## Models
- Exercise-1: `claude-haiku-4-5-20251001` (2026-08-29)
- Exercise-2: `claude-haiku-4-5-20251001` (research), `claude-sonnet-4-20250514` (synthesis/coordinator) (2026-08-31)
- Exercise-3: `claude-haiku-4-5-20251001` (2026-08-31)

# CCAR-F-Exercises - Claude Certified Foundations

| Exercise | Topic | Time |
|----------|-------|------|
| [Exercise-1](Exercise-1/) | Multi-Tool Agent Loop (Messages API) | 45 min |
| [Exercise-2](Exercise-2/) | Subagent Invocation and Context Passing — Structured Metadata | 50 min |
| [Exercise-3](Exercise-3/) | Workflow Enforcement and Handoff — Prerequisite Gate for Financial Operations | 60 min |
| [Exercise-4](Exercise-4/) | Agent SDK Hooks for Normalisation and Policy Enforcement | 60 min |
| [Exercise-5](Exercise-5/) | Multi-Pass Code Review Pipeline — Attention Dilution Build Exercise | 60 min |
| [Task Decomposition](Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md) | Task Decomposition Strategies — Fixed Sequential Pipelines vs Dynamic Adaptive + Attention Dilution (supplement) | — |

> **New:** Task Decomposition Strategies — see `WORKFLOW_ENFORCEMENT.md:11` + `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md` + `CODE_MAP.md:5A`. Two patterns (fixed pipeline / prompt chaining vs dynamic adaptive) and the attention dilution multi-pass fix (per-file local + cross-file integration). Practice scenario answer **D** (A is partial — batching without integration misses cross-file). Exam traps: larger context window ≠ fix, stronger prompt ≠ fix, single-pass ≠ multi-pass.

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
- `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md` — **NEW** — Task decomposition strategies: fixed sequential pipelines (prompt chaining) vs dynamic adaptive decomposition + attention dilution failure mode — multi-pass architecture (per-file local + cross-file integration) + 14-file code review example + 4 exam traps + practice scenario (D correct, A partial — batching without integration) + concept checks + build coach SDK wiring

**Run**
```bash
cd Exercise-3
python agent.py                # mocked demo — 3 tests, no API key
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python agent.py --live         # live Messages API loop with real gate enforcement
```

See [Exercise-3/README.md](Exercise-3/README.md) for full architecture, hook semantics, and verification details.

---

## Exercise 4 — Agent SDK Hooks for Normalisation and Policy Enforcement (60 min)

Build Exercise — recreates exam data-format chaos: three MCP tools return dates/statuses in different formats; PostToolUse normalises to canonical, PreToolUse enforces deterministic policy (threshold + AML prerequisite).

**What you'll learn**
- Distinction `PostToolUse` (after execution, data normalisation) vs `PreToolUse` (before execution, policy enforcement)
- Why hooks provide deterministic guarantees prompts cannot match (100% vs 95%)
- How to normalise heterogeneous formats (Unix epoch / ISO 8601 / DD/MM/YYYY + numeric/string/single-char statuses) into consistent schema
- How to implement threshold-based (`process_refund` > $500 → escalation) and prerequisite-based (`transfer_funds` requires `aml_check` pass) policy via PreToolUse
- Decision framework: hooks for 100% requirements, prompts for preferences

**Structure**
- `Exercise-4/tools.py` — 6 tools: `tool_a_lookup` (epoch 1710489600 + 200), `tool_b_lookup` (ISO + active), `tool_c_lookup` (DD/MM/YYYY + S), `aml_check`, `transfer_funds`, `process_refund` — see Step 1 chaos
- `Exercise-4/gate.py` — `SessionState` (`aml_passed`, `is_aml_verified()`, `record_aml_pass()`), `ENFORCEMENT_SPECTRUM`, `SDK_HOOKS_EXAMPLE`
- `Exercise-4/hooks.py` — `handle_post_tool_use` (dates→ISO 8601 via type/regex, statuses→English via `STATUS_MAP` + `DD_MM_YYYY_RE`), `handle_pre_tool_use` (threshold ESC + AML prerequisite), `UNIFIED_HOOKS_CONFIG`, `FDE_UNIFIED_DEPLOYMENT_CONTRACT`
- `Exercise-4/agent.py` — `dispatch_tool` (Pre→impl→Post), 6 verification tests (Step 1 chaos, Step 2 normalisation, Step 3 consistent view, Step 4 refund threshold, Step 5 AML prerequisite, Step 6 combined) + live Messages API loop

**Run**
```bash
cd Exercise-4
python agent.py                # mocked demo — 6 tests, no API key
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python agent.py --live         # live Messages API loop — forces all three lookups + blocked refund/transfer
```

See [Exercise-4/README.md](Exercise-4/README.md) for full architecture, hook directions, and verification details.

---

## Exercise 5 — Multi-Pass Code Review Pipeline (60 min)

Build Exercise — recreates exam 14-file attention dilution: single-pass baseline (diluted, contradictory) vs multi-pass (per-file local + cross-file integration) structural fix.

**What you'll learn**
- Why attention dilution produces inconsistent depth across files in single-pass reviews
- How multi-pass architecture (per-item + cross-item) solves the structural attention allocation problem
- The difference between fixed sequential pipelines and dynamic adaptive decomposition
- Why batching without a cross-file integration pass still misses cross-cutting issues
- How to identify attention dilution artefacts: same pattern flagged in one file, approved in another
- Create a code review agent that accepts a directory path containing at least 10 source files

**Structure**
- `Exercise-5/pipeline.py` — 6 steps: `load_codebase` (14 files, 10+ threshold) + `single_pass_review` (diluted baseline) + `per_file_review` (structured `FileReview{fileName, issues[{line, severity, description}], bugCount}`) + `cross_file_pass` (data flow, API consistency, pattern) + `compare_results` (std dev + drop-off) + `find_contradictions` (forEach File_03 vs File_11) + `extract_import_graph`/`find_duplicate_patterns` + live Messages API loop
- `Exercise-5/sample_codebase/` — 14 TypeScript files (`File_01.ts`–`File_14.ts`) with mixed good/bugs + repeated patterns: `forEach` in `File_03`/`File_11`/`File_14`, SQL injection in `File_04/10/11/12/13/14`, null pointers in `File_01/03/06/10/11/12/13/14`, import chains for cross-file data flow (`File_12 .data` vs `File_14 .value`)
- `Exercise-5/comparison_output.json` — generated artifact after `python pipeline.py` (single + per-file + cross-file + stats + contradictions)

**Run**
```bash
cd Exercise-5
python pipeline.py                # mocked demo — all 6 steps, no API key (deterministic artefacts)
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python pipeline.py --live         # live Messages API — forces real review with same 6 steps
python pipeline.py --dir ./sample_codebase --live  # custom directory
```

See [Exercise-5/README.md](Exercise-5/README.md) for full architecture, step-by-step nudges/guidance/starters, and verification details.

---

## Models
- Exercise-1: `claude-haiku-4-5-20251001` (2026-08-29)
- Exercise-2: `claude-haiku-4-5-20251001` (research), `claude-sonnet-4-20250514` (synthesis/coordinator) (2026-08-31)
- Exercise-3: `claude-haiku-4-5-20251001` (2026-08-31)
- Exercise-4: `claude-haiku-4-5-20251001` (2026-08-31)
- Exercise-5: `claude-haiku-4-5-20251001` (mocked), `claude-sonnet-4-20250514` (live when `--live`) (2026-09-07)

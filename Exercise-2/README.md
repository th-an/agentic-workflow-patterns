# Subagent Invocation and Context Passing — Context Passing with Structured Metadata

> **Exercise 2** · 50 minutes · CCAR-F (Claude Certified Foundations)

Demonstrates the coordinator pattern that prevents **attribution failures** in multi-agent synthesis: structured metadata must travel with content from research subagents through the coordinator to the synthesis subagent, and independent research subagents must be spawned **in parallel** for reduced latency.

---

## What you'll learn

| # | Concept | Why it matters (exam angle) |
|---|---------|-----------------------------|
| 1 | `allowedTools` must include `Task` (alias `Agent`) | Hard gate for spawning — without it, `query()` cannot invoke any subagent. Tested as binary requirement. |
| 2 | Scoped subagent definitions (`AgentDefinition`) | Each subagent gets `description` + `prompt` + restricted `tools` matching its role. |
| 3 | Structured metadata separating content from attribution | `Finding` type with `claim`/`analysis` vs `source_url`/`document_name`/`page_number`/`confidence`/`retrieved_by`. |
| 4 | Pass **complete** structured results to synthesis | Stripping metadata before synthesis is the root cause of unsourced claims — pass the full array. |
| 5 | Verify every synthesis claim has URL + page citation | Trace orphaned claims back to coordinator context passing, not synthesis prompt. |
| 6 | Parallel `Task` calls for independent subagents | `asyncio.gather` / multiple `Task` tool calls in one coordinator response — `max` latency, not `sum`. |

---

## Architecture

```
                ┌─────────────────────────────────────┐
                │  Coordinator (query + allowedTools) │
                │  allowedTools: [Read, Task, Agent]  │  ← Step 1: Task/Agent required
                │  agents: {web, doc, synthesis}      │
                └──────────┬──────────────┬───────────┘
                           │              │
              ┌────────────▼──────┐ ┌─────▼────────────────┐
              │ web_search_agent  │ │ document_analysis    │  ← Step 6: parallel
              │ tools: WebSearch, │ │ tools: Read, Grep,   │     (same turn)
              │        WebFetch   │ │        Glob          │  ← Step 2: scoped
              └────────────┬──────┘ └─────┬────────────────┘
                           │              │
                           ▼              ▼
                      Finding[]      Finding[]              ← Step 3: structured
                      {claim, source_url, document_name, page_number, confidence, retrieved_by}
                           │              │
                           └──────┬───────┘
                                  │  complete JSON (no stripping)  ← Step 4
                           ┌──────▼──────┐
                           │ synthesis_  │
                           │   agent     │  tools: [] (reasoning only)
                           └──────┬──────┘
                                  │
                           SynthesisReport
                      every claim -> [doc, p.N](url)      ← Step 5: verified
```

---

## Structured output format (Step 3)

```typescript
interface Finding {
  // Content — what is claimed
  claim: string;
  analysis: string;

  // Metadata — where it came from (separated, never stripped)
  source_url: string;       // https://...  or  file://...
  document_name: string;    // page title / filename
  page_number: number | null; // null for web, int for documents
  confidence: number;       // 0.0–1.0
  retrieved_by: "web_search_agent" | "document_analysis_agent";
}
```

JSON Schema is in `models.py:Finding` / `FINDING_JSON_SCHEMA`.

**Attribution failure pattern (exam trap):**
```python
# BAD — coordinator strips metadata
claims_only = [f.claim for f in findings]
synthesis_prompt = f"Summarize: {claims_only}"  # -> synthesis cannot cite

# GOOD — coordinator preserves everything
synthesis_prompt = f"Synthesize these findings (preserve all citations):\n{json.dumps([f.to_dict() for f in findings])}"
```

---

## Subagent definitions (Step 2)

Defined in `agents.py` as `AgentDefinition` objects — the exact shape the SDK expects under `ClaudeCodeOptions.agents`:

```python
from claude_code_sdk import AgentDefinition, ClaudeCodeOptions, query
# v2.1.63 renamed Task -> Agent; Task still works as alias — include both in allowedTools

WEB_SEARCH_AGENT = AgentDefinition(
    description="Web search specialist...",
    prompt="You are a web search specialist. Use only WebSearch/WebFetch...",
    tools=["WebSearch", "WebFetch"],
)

DOCUMENT_ANALYSIS_AGENT = AgentDefinition(
    description="Document analysis specialist...",
    prompt="You are a document analysis specialist. Use only Read/Grep/Glob...",
    tools=["Read", "Grep", "Glob"],
)

SYNTHESIS_AGENT = AgentDefinition(
    description="Synthesis specialist...",
    prompt="You are a synthesis specialist...",
    tools=[],  # reasoning only — relies on passed context
)

options = ClaudeCodeOptions(
    allowed_tools=["Read", "Task", "Agent"],  # Step 1
    agents={
        "web_search_agent": WEB_SEARCH_AGENT,
        "document_analysis_agent": DOCUMENT_ANALYSIS_AGENT,
        "synthesis_agent": SYNTHESIS_AGENT,
    },
)
async for msg in query(prompt=coordinator_prompt, options=options):
    ...
```

Coordinator **parallel** spawning (Step 6) — two `Task` calls in one response:

```
Coordinator turn:  Task(subagent_type="web_search_agent", prompt="...")  ─┐
                   Task(subagent_type="document_analysis_agent", prompt="...") ─┤ same response
                   → wait for both → Task(subagent_type="synthesis_agent", prompt="<full JSON>")
```

Mock equivalent in this repo (no API key): `asyncio.gather(mock_web_search_agent(...), mock_document_analysis_agent(...))`.

---

## Files

| File | Purpose |
|------|---------|
| `models.py` | `Finding`, `SynthesisReport`, `FINDING_JSON_SCHEMA`, `verify_attribution()` |
| `agents.py` | `AgentDefinition` stubs + `WEB_SEARCH_AGENT`, `DOCUMENT_ANALYSIS_AGENT`, `SYNTHESIS_AGENT`, `AGENT_REGISTRY` |
| `coordinator.py` | Coordinator with all 6 steps; parallel research + synthesis + verification |
| `documents/` | Sample text stand-ins for PDFs/docs read by document agent |
| `synthesis_report.json` | Generated output (after `python coordinator.py`) |

---

## Run

```bash
cd Exercise-2

# Mocked demo (no API key needed) — demonstrates all 6 steps with verification
python coordinator.py

# Live SDK mode (requires ANTHROPIC_API_KEY and claude-code-sdk)
pip install claude-code-sdk   # or claude-agent-sdk (same API, new name)
export ANTHROPIC_API_KEY="sk-ant-..."
python coordinator.py --live
```

Expected mocked output:

```
[Step 1] Coordinator allowedTools check:
  allowedTools = ['Read', 'Task', 'Agent']
  ✓ PASS: Task/Agent present — subagent spawning enabled
  agents = ['web_search_agent', 'document_analysis_agent', 'synthesis_agent']

[Coordinator] Spawning research subagents IN PARALLEL (single turn, 2 Task calls)...
[Coordinator] Both subagents completed in 0.40s (parallel; sequential would be ~0.70s)
  - web_search_agent: 2 findings
  - document_analysis_agent: 2 findings

[Step 5] Synthesis report — every claim must cite source URL + page number:
  1. Global EV sales reached 14 million... -> [IEA Global EV Outlook 2024](https://www.iea.org/...)
  2. Battery costs fell to $139/kWh...     -> [BNEF Battery Price Survey 2023](https://about.bnef.com/...)
  3. Our Q4 internal sales...              -> [Q4_Earnings_Report.pdf, p.12](file://...)
  4. Supply chain risk...                  -> [Supply_Chain_Assessment.docx, p.4](file://...)

[Verification] Attribution check:
  ✓ PASS: All claims attributed with source_url + document/page
```

---

## Fork vs parallel Task invocation

| Pattern | When | Latency |
|---------|------|---------|
| `fork_session` / sequential `query()` | Dependent tasks (synthesis after research) | Sum |
| **Parallel `Task` tool calls in one response** | **Independent tasks** (web + docs) | **Max** |

Independent research agents have no data dependency — use parallel. Synthesis depends on both, so it runs after `gather`.

---

## Verification (Step 5)

`SynthesisReport.verify_attribution()` in `models.py:verify_attribution` checks:
- every `claim` has non-empty `source_url`
- every `claim` has non-empty `document_name`
- document-sourced claims have `page_number != null`

If any check fails, **trace back to coordinator context passing** (was metadata stripped?) — do not blame the synthesis prompt.

---

## Model

`claude-haiku-4-5-20251001` for research agents, `claude-sonnet-4-20250514` for synthesis/coordinator (as of 2026-08-31).

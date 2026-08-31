"""
Coordinator — Implements all 6 exam steps for Context Passing with Structured Metadata

Exam context: Claude Agent SDK (formerly Claude Code SDK) — query() + AgentDefinition + Task tool

Steps covered:
  1. allowedTools must include Task (alias Agent) — hard gate for subagent spawning
  2. Two subagents with scoped tools (web search / document analysis)
  3. Structured output format separating content from metadata (Finding)
  4. Pass COMPLETE structured results to synthesis (preserve all metadata)
  5. Verify synthesis output attribution (every claim -> URL + page)
  6. Parallel Task invocation for independent subagents (latency)

Run:
  pip install anthropic  # real API calls
  # or run without API key for mocked demo (default)
  python coordinator.py
  python coordinator.py --live  # requires ANTHROPIC_API_KEY

SDK import (when live):
  # pip install claude-code-sdk  (or claude-agent-sdk, same API)
  from claude_code_sdk import query, ClaudeCodeOptions, AgentDefinition
  # v2.1.63 renamed Task -> Agent but Task still works as alias; include both for compat
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from models import Finding, SynthesisReport, SynthesisClaim
from agents import AGENT_REGISTRY

# ---------------------------------------------------------------------------
# Try real SDK import; fall back to mocks if not installed / no API key
# ---------------------------------------------------------------------------
try:
    from claude_code_sdk import query as sdk_query, ClaudeCodeOptions, AgentDefinition  # type: ignore
    HAS_SDK = True
except ImportError:
    try:
        from claude_agent_sdk import query as sdk_query, ClaudeCodeOptions, AgentDefinition  # type: ignore
        HAS_SDK = True
    except ImportError:
        HAS_SDK = False
        sdk_query = None  # type: ignore
        ClaudeCodeOptions = None  # type: ignore
        AgentDefinition = None  # type: ignore

# ---------------------------------------------------------------------------
# STEP 1: Coordinator allowedTools must include Task (or Agent)
# This is the hard gate — without it, Task tool calls are rejected.
# Include both "Task" and "Agent" for compatibility (v2.1.63 rename).
# ---------------------------------------------------------------------------
COORDINATOR_ALLOWED_TOOLS = [
    "Read",        # coordinator may read synthesis output / verify
    "WebSearch",   # fallback if needed directly (but delegates to subagents)
    "Task",        # <-- REQUIRED: enables subagent spawning
    "Agent",       # <-- alias for Task in SDK v2.1.63 — include both
]

def build_coordinator_options():
    """
    Step 1 verification: query() call whose options include allowedTools
    explicitly containing Agent (or Task) plus subagent definitions.
    """
    if not HAS_SDK:
        # Mock options object for demo / verification printing
        return {
            "allowed_tools": COORDINATOR_ALLOWED_TOOLS,
            "agents": {k: {"description": v.description, "tools": v.tools} for k, v in AGENT_REGISTRY.items()},
            "model": "claude-sonnet-4-20250514",
        }
    # Real SDK options
    return ClaudeCodeOptions(  # type: ignore
        allowed_tools=COORDINATOR_ALLOWED_TOOLS,
        agents={k: sdk_agent for k, sdk_agent in _to_sdk_agents().items()},  # type: ignore
        model="claude-sonnet-4-20250514",
        max_turns=10,
    )

def _to_sdk_agents():
    """Convert our dataclass definitions to SDK AgentDefinition objects if needed."""
    if not HAS_SDK:
        return AGENT_REGISTRY
    # If already SDK types, just adapt prompt field name differences
    converted = {}
    for name, agent in AGENT_REGISTRY.items():
        converted[name] = AgentDefinition(  # type: ignore
            description=agent.description,
            prompt=agent.prompt,
            tools=agent.tools,
            model=agent.model,
        )
    return converted

# ---------------------------------------------------------------------------
# Mock subagent implementations (used when no API key / no SDK)
# In live mode these would be Task tool calls executed by the coordinator
# ---------------------------------------------------------------------------
async def mock_web_search_agent(query: str) -> list[Finding]:
    """Simulates web_search_agent returning structured findings with URLs."""
    await asyncio.sleep(0.3)  # simulate latency
    return [
        Finding(
            claim="Global EV sales reached 14 million units in 2023, a 35% year-over-year increase.",
            analysis="IEA Global EV Outlook 2024 reports 14M sales in 2023 vs 10.2M in 2022.",
            source_url="https://www.iea.org/reports/global-ev-outlook-2024",
            document_name="IEA Global EV Outlook 2024",
            page_number=None,
            confidence=0.92,
            retrieved_by="web_search_agent",
        ),
        Finding(
            claim="Battery costs fell to $139/kWh in 2023, down 14% from 2022.",
            analysis="BloombergNEF Lithium-ion Battery Price Survey 2023.",
            source_url="https://about.bnef.com/blog/battery-pack-prices-fall-to-139-kwh/",
            document_name="BNEF Battery Price Survey 2023",
            page_number=None,
            confidence=0.88,
            retrieved_by="web_search_agent",
        ),
    ]

async def mock_document_analysis_agent(document_dir: str) -> list[Finding]:
    """Simulates document_analysis_agent reading local files with page refs."""
    await asyncio.sleep(0.4)
    # In real agent this would Read/Grep the files in document_dir
    return [
        Finding(
            claim="Our Q4 internal sales report shows EV revenue grew 42% YoY to $3.2B.",
            analysis="Extracted from Q4_Earnings_Report.pdf page 12, revenue table.",
            source_url="file://documents/Q4_Earnings_Report.pdf",
            document_name="Q4_Earnings_Report.pdf",
            page_number=12,
            confidence=0.95,
            retrieved_by="document_analysis_agent",
        ),
        Finding(
            claim="Supply chain risk assessment flags lithium availability as 'high risk' for 2025.",
            analysis="Supply_Chain_Assessment.docx page 4, risk matrix row 3.",
            source_url="file://documents/Supply_Chain_Assessment.docx",
            document_name="Supply_Chain_Assessment.docx",
            page_number=4,
            confidence=0.84,
            retrieved_by="document_analysis_agent",
        ),
    ]

async def mock_synthesis_agent(findings: list[Finding]) -> SynthesisReport:
    """
    Step 4: Receives COMPLETE structured findings (all metadata intact).
    Step 5: Produces report where every claim is attributed.

    ANTI-PATTERN (what NOT to do):
      # BAD — stripping metadata before passing:
      claims_only = [f.claim for f in findings]  # loses source_url, page_number!
      synthesis_prompt = f"Summarize: {claims_only}"  # -> unsourced claims

    CORRECT (this function):
      Pass the full Finding objects serialized with all fields.
    """
    await asyncio.sleep(0.2)
    # Build synthesis prompt with complete structured results preserved
    findings_json = json.dumps([f.to_dict() for f in findings], indent=2)
    print("\n[Coordinator -> Synthesis] Passing complete findings (metadata preserved):")
    print(findings_json[:800] + ("..." if len(findings_json) > 800 else ""))

    # Synthesis produces one claim per finding, preserving attribution
    claims = [
        SynthesisClaim(
            claim=f.claim,
            source_url=f.source_url,
            document_name=f.document_name,
            page_number=f.page_number,
            confidence=f.confidence,
        )
        for f in findings
    ]
    return SynthesisReport(
        summary="EV market shows strong growth (14M sales, battery costs down) but internal supply chain risks remain. Revenue growth of 42% aligns with market trend.",
        claims=claims,
        methodology="Parallel web search + document analysis; synthesis preserved all source metadata.",
    )

# ---------------------------------------------------------------------------
# STEP 6: Parallel spawning — independent subagents in single coordinator turn
# ---------------------------------------------------------------------------
async def run_parallel_research(query: str, document_dir: str) -> list[Finding]:
    """
    Correct pattern: spawn both research subagents in parallel via multiple
    Task tool calls in a single response (asyncio.gather == parallel Task calls).

    Latency: max(web_search, doc_analysis) instead of sum.

    Sequential (BAD for exam):
      web_findings = await mock_web_search_agent(query)
      doc_findings = await mock_document_analysis_agent(document_dir)  # waits

    Parallel (GOOD):
      web_findings, doc_findings = await asyncio.gather(
          mock_web_search_agent(query),
          mock_document_analysis_agent(document_dir),
      )
    """
    print("\n[Coordinator] Spawning research subagents IN PARALLEL (single turn, 2 Task calls)...")
    import time
    start = time.perf_counter()

    # This is the Task-tool equivalent of:
    #   Task(subagent_type="web_search_agent", prompt="...")  \\
    #   Task(subagent_type="document_analysis_agent", prompt="...")
    # emitted in the SAME assistant response.
    web_findings, doc_findings = await asyncio.gather(
        mock_web_search_agent(query),
        mock_document_analysis_agent(document_dir),
    )

    elapsed = time.perf_counter() - start
    # Sequential would have taken ~0.7s; parallel takes ~0.4s (max)
    print(f"[Coordinator] Both subagents completed in {elapsed:.2f}s (parallel; sequential would be ~0.70s)")
    print(f"  - web_search_agent: {len(web_findings)} findings")
    print(f"  - document_analysis_agent: {len(doc_findings)} findings")
    return web_findings + doc_findings


async def run_coordinator(query: str = "EV market growth and supply chain risks in 2023-2024"):
    print("=" * 72)
    print("Subagent Invocation and Context Passing — Coordinator Demo")
    print("=" * 72)

    # Step 1: Verify coordinator options
    opts = build_coordinator_options()
    print("\n[Step 1] Coordinator allowedTools check:")
    allowed = opts["allowed_tools"] if isinstance(opts, dict) else opts.allowed_tools  # type: ignore
    print(f"  allowedTools = {allowed}")
    assert "Task" in allowed or "Agent" in allowed, "FAIL: allowedTools must include Task or Agent"
    print("  ✓ PASS: Task/Agent present — subagent spawning enabled")

    if isinstance(opts, dict):
        print(f"  agents = {list(opts['agents'].keys())}")
    else:
        print(f"  agents = {list(opts.agents.keys())}")  # type: ignore

    # Step 6: Parallel research
    findings = await run_parallel_research(query, document_dir="documents")

    # Step 3: Show structured output format (content vs metadata separation)
    print("\n[Step 3] Structured output — content vs metadata separation:")
    for f in findings:
        print(f"  claim: {f.claim[:60]}...")
        print(f"    -> source_url={f.source_url} | doc={f.document_name} | page={f.page_number} | conf={f.confidence} | by={f.retrieved_by}")

    # Step 4: Pass complete structured results to synthesis (no stripping)
    print("\n[Step 4] Passing COMPLETE structured results to synthesis_agent (no metadata stripped)...")
    report = await mock_synthesis_agent(findings)

    # Step 5: Verify attribution
    print("\n[Step 5] Synthesis report — every claim must cite source URL + page number:")
    print(f"\n  Summary: {report.summary}\n")
    for i, c in enumerate(report.claims, 1):
        page = f", p.{c.page_number}" if c.page_number is not None else ""
        print(f"  {i}. {c.claim}")
        print(f"     -> [{c.document_name}{page}]({c.source_url}) conf={c.confidence}")

    passed, errors = report.verify_attribution()
    print("\n[Verification] Attribution check:")
    if passed:
        print("  ✓ PASS: All claims attributed with source_url + document/page")
    else:
        print("  ✗ FAIL:")
        for e in errors:
            print(f"    - {e}")

    # Write report to disk
    out_path = Path(__file__).parent / "synthesis_report.json"
    out_path.write_text(report.to_json())
    print(f"\n[Output] Synthesis report written to {out_path}")

    # Demonstrate the failure mode for comparison
    print("\n" + "-" * 72)
    print("Attribution failure demo (what happens if metadata is stripped):")
    print("-" * 72)
    stripped_claims = [f.claim for f in findings]  # BAD: lose metadata
    print(f"  Stripped to text only: {stripped_claims[0][:50]}...")
    fake_report = SynthesisReport(
        summary="Stripped version",
        claims=[SynthesisClaim(claim=c, source_url="", document_name="", page_number=None, confidence=0) for c in stripped_claims],
        methodology="Metadata stripped — root cause of orphaned claims",
    )
    passed2, errors2 = fake_report.verify_attribution()
    print(f"  Verification: {'PASS' if passed2 else 'FAIL'} — {len(errors2)} errors (expected)")
    for e in errors2[:2]:
        print(f"    - {e}")
    print("  -> Root cause: coordinator passed content without structured metadata")
    print("  -> Fix: pass complete Finding objects (claim + source_url + page_number + ...)")

    print("\n" + "=" * 72)
    print("Demo complete. All 6 exam steps demonstrated.")
    print("=" * 72)
    return report


# ---------------------------------------------------------------------------
# Live SDK path (when ANTHROPIC_API_KEY is set and SDK installed)
# ---------------------------------------------------------------------------
async def run_live_coordinator(user_query: str):
    """
    Live implementation using actual SDK query() calls.
    Shows the exact pattern the exam expects to see in code review.
    """
    if not HAS_SDK:
        print("SDK not installed: pip install claude-code-sdk  (or claude-agent-sdk)")
        return
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("Set ANTHROPIC_API_KEY for live mode")
        return

    # The exam expects to SEE this structure in review:
    #
    #   options = ClaudeCodeOptions(
    #       allowed_tools=["Read", "Task", "Agent"],  # Task/Agent required
    #       agents={
    #           "web_search_agent": AgentDefinition(...),
    #           "document_analysis_agent": AgentDefinition(...),
    #           "synthesis_agent": AgentDefinition(...),
    #       }
    #   )
    #   async for msg in query(prompt=coordinator_prompt, options=options):
    #       ...
    #
    # And inside the coordinator prompt, parallel Task invocations:
    #   Task(subagent_type="web_search_agent", prompt="Search for ...")
    #   Task(subagent_type="document_analysis_agent", prompt="Analyze ...")
    #   (both in same tool-call block == parallel)

    options = build_coordinator_options()
    coordinator_prompt = f"""
You are the coordinator. Research this topic: {user_query}

Steps:
1. Spawn BOTH subagents IN PARALLEL (two Task calls in one response):
   - Task(subagent_type="web_search_agent", prompt="Search the web for ... return Finding JSON")
   - Task(subagent_type="document_analysis_agent", prompt="Analyze documents in ./documents ... return Finding JSON")
2. Wait for both to complete.
3. Pass the COMPLETE findings arrays (with all metadata fields) to synthesis_agent:
   Task(subagent_type="synthesis_agent", prompt="Synthesize these findings: <PASTE FULL JSON> Preserve all citations.")
4. Return the final attributed report.
"""
    print(f"[Live] Coordinator prompt:\n{coordinator_prompt}")
    print(f"[Live] Options: allowed_tools={options.allowed_tools}, agents={list(options.agents.keys())}")  # type: ignore
    async for message in sdk_query(prompt=coordinator_prompt, options=options):  # type: ignore
        print(message)


if __name__ == "__main__":
    if "--live" in sys.argv:
        asyncio.run(run_live_coordinator("EV market growth and supply chain risks 2023-2024"))
    else:
        asyncio.run(run_coordinator())

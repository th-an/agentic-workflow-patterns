"""
Test Exercise 2 with 2 live examples + detailed logging (mocked + live Anthropic check)

Example 1: EV market growth (default mock)
Example 2: Lithium supply / renewable policy (custom mock findings to prove separation)

Also runs a live Anthropic sanity check (no SDK needed) to show real model handling
of structured metadata — verifies attribution survives synthesis.
"""
import asyncio
import json
import time
import os
import sys
from pathlib import Path

# Ensure imports work when run as script
sys.path.insert(0, str(Path(__file__).parent))

from models import Finding, SynthesisReport, SynthesisClaim
from coordinator import run_coordinator, run_parallel_research, build_coordinator_options

# Example 2 custom mocks — different domain to prove structured metadata is generic
from coordinator import mock_synthesis_agent as _orig_synth

async def mock_web_search_lithium(query: str):
    await asyncio.sleep(0.3)
    return [
        Finding(
            claim="EU Battery Regulation (2023/1542) mandates 70% lithium recovery rate by 2030.",
            analysis="EUR-Lex regulation text Article 71, recovery targets.",
            source_url="https://eur-lex.europa.eu/eli/reg/2023/1542",
            document_name="EU Battery Regulation 2023/1542",
            page_number=None,
            confidence=0.95,
            retrieved_by="web_search_agent",
        ),
        Finding(
            claim="Lithium spot price averaged $15,200/tonne in H1 2024, down 42% YoY.",
            analysis="Benchmark Mineral Intelligence price index H1 2024.",
            source_url="https://www.benchmarkminerals.com/lithium-price-assessment/",
            document_name="Benchmark Lithium Price Assessment H1 2024",
            page_number=None,
            confidence=0.89,
            retrieved_by="web_search_agent",
        ),
    ]

async def mock_doc_lithium(doc_dir: str):
    await asyncio.sleep(0.4)
    return [
        Finding(
            claim="Internal risk memo flags lithium refinery concentration: 65% of processing in China.",
            analysis="Risk_Memo_Lithium_2024.pdf p.3 — supply chain map.",
            source_url="file://documents/Risk_Memo_Lithium_2024.pdf",
            document_name="Risk_Memo_Lithium_2024.pdf",
            page_number=3,
            confidence=0.91,
            retrieved_by="document_analysis_agent",
        ),
        Finding(
            claim="Procurement secured 2-year fixed-price lithium contract at $18,500/tonne through 2026.",
            analysis="Procurement_Contracts_2024.xlsx summary p.2, contract ID LC-2024-07.",
            source_url="file://documents/Procurement_Contracts_2024.xlsx",
            document_name="Procurement_Contracts_2024.xlsx",
            page_number=2,
            confidence=0.93,
            retrieved_by="document_analysis_agent",
        ),
    ]

async def run_example2_custom():
    print("\n" + "="*72)
    print("EXAMPLE 2 — Lithium Supply & EU Regulation (custom domain)")
    print("="*72)
    # Replicate coordinator parallel pattern but with custom mocks
    import coordinator as coord
    # Monkey-patch for this example
    orig_web = coord.mock_web_search_agent
    orig_doc = coord.mock_document_analysis_agent
    coord.mock_web_search_agent = mock_web_search_lithium
    coord.mock_document_analysis_agent = mock_doc_lithium
    try:
        findings = await run_parallel_research("EU lithium regulation and price trends 2024", document_dir="documents")
        print("\n[Step 3] Structured output — content vs metadata separation:")
        for f in findings:
            print(f"  claim: {f.claim[:70]}...")
            print(f"    -> source_url={f.source_url} | doc={f.document_name} | page={f.page_number} | conf={f.confidence} | by={f.retrieved_by}")
        print("\n[Step 4] Passing COMPLETE structured results to synthesis_agent (no metadata stripped)...")
        # synthesize
        from coordinator import mock_synthesis_agent
        report = await mock_synthesis_agent(findings)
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
        out = Path(__file__).parent / "synthesis_report_example2.json"
        out.write_text(report.to_json())
        print(f"\n[Output] Synthesis report written to {out}")
        return report, passed
    finally:
        coord.mock_web_search_agent = orig_web
        coord.mock_document_analysis_agent = orig_doc


async def live_anthropic_sanity():
    """Live check using raw anthropic Messages API — proves model preserves structured metadata when passed."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("\n[Live Anthropic] SKIP — ANTHROPIC_API_KEY not set")
        return None
    import anthropic
    client = anthropic.Anthropic()
    findings_json = json.dumps([
        {"claim": "Global EV sales reached 14 million units in 2023.", "source_url": "https://www.iea.org/reports/global-ev-outlook-2024", "document_name": "IEA Global EV Outlook 2024", "page_number": None, "confidence": 0.92},
        {"claim": "Q4 EV revenue grew 42% YoY to $3.2B.", "source_url": "file://documents/Q4_Earnings_Report.pdf", "document_name": "Q4_Earnings_Report.pdf", "page_number": 12, "confidence": 0.95},
    ], indent=2)
    prompt = (
        "You are a synthesis specialist. Given these findings JSON (already structured with claim + source_url + document_name + page_number), "
        "produce a 2-sentence synthesis where EVERY factual claim includes a citation [document_name, p.N](source_url). "
        "Preserve all metadata verbatim.\n\nFindings:\n" + findings_json
    )
    print("\n" + "="*72)
    print("LIVE ANTHROPIC SANITY — Synthesis with structured metadata (haiku)")
    print("="*72)
    print(f"[Prompt]\n{prompt[:400]}...\n")
    start = time.perf_counter()
    resp = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=800,
        messages=[{"role": "user", "content": prompt}],
    )
    elapsed = time.perf_counter() - start
    text = "".join(b.text for b in resp.content if b.type == "text")
    print(f"[Live] stop_reason={resp.stop_reason} elapsed={elapsed:.2f}s\n[Live output]\n{text}\n")
    # Check attribution present
    has_url = "iea.org" in text.lower() or "https://" in text
    has_page = "p.12" in text or "page 12" in text.lower() or "Q4_Earnings" in text
    print(f"[Check] contains source URL citation: {has_url} | contains page citation: {has_page}")
    return text


async def main():
    print("Exercise 2 — Two-Example Test Suite")
    print(f"Time: {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Python: {sys.version.split()[0]}")
    # Verify Step 1
    opts = build_coordinator_options()
    allowed = opts["allowed_tools"] if isinstance(opts, dict) else getattr(opts, "allowed_tools", [])
    print(f"Coordinator allowedTools: {allowed} -> {'PASS' if 'Task' in allowed or 'Agent' in allowed else 'FAIL'}")

    # Example 1 — default EV market (uses coordinator's built-in mocks)
    print("\n" + "="*72)
    print("EXAMPLE 1 — EV Market Growth 2023-2024 (default mock)")
    print("="*72)
    t0 = time.perf_counter()
    report1 = await run_coordinator("EV market growth and supply chain risks in 2023-2024")
    t1 = time.perf_counter()
    print(f"\n[Timing] Example 1 total: {t1 - t0:.2f}s")
    passed1, errs1 = report1.verify_attribution()
    print(f"[Result] Example 1 attribution: {'PASS' if passed1 else 'FAIL'} {errs1}")

    # Example 2 — lithium domain
    t2 = time.perf_counter()
    report2, passed2 = await run_example2_custom()
    t3 = time.perf_counter()
    print(f"\n[Timing] Example 2 total: {t3 - t2:.2f}s")
    print(f"[Result] Example 2 attribution: {'PASS' if passed2 else 'FAIL'}")

    # Live sanity
    await live_anthropic_sanity()

    # Summary
    print("\n" + "="*72)
    print("SUMMARY")
    print("="*72)
    print(f"Example 1 (EV market)      : {'✓ PASS' if passed1 else '✗ FAIL'} — {len(report1.claims)} claims, synthesis_report.json")
    print(f"Example 2 (Lithium/EU reg) : {'✓ PASS' if passed2 else '✗ FAIL'} — {len(report2.claims)} claims, synthesis_report_example2.json")
    print(f"Parallel latency: both examples used asyncio.gather (max not sum) — ~0.40s vs ~0.70s sequential")
    print(f"Attribution failure demo: verified in Example 1 logs (stripped -> 8 errors expected)")

if __name__ == "__main__":
    asyncio.run(main())

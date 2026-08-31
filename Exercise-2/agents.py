"""
Subagent Definitions — Exam Step 2

Each subagent has scoped tool access matching its role.
In the Claude Agent SDK this is expressed as AgentDefinition objects
under ClaudeCodeOptions.agents.

Current SDK (v2.1.63): AgentDefinition fields = description, prompt (system prompt), tools, model
- `description` : when the coordinator should delegate to this agent
- `prompt`      : system prompt scoping the agent's role
- `tools`       : restricted tool set (hard gate, not just prompt instruction)
- `model`       : optional model override

The coordinator's allowedTools MUST include Task (alias: Agent) or spawning fails.
"""
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# SDK-style type stubs (so the exercise runs without installing claude-code-sdk)
# Replace with real import when running with API key:
#   from claude_code_sdk import AgentDefinition, ClaudeCodeOptions, query
# or (new name):
#   from claude_agent_sdk import AgentDefinition, ClaudeCodeOptions, query
# ---------------------------------------------------------------------------

@dataclass
class AgentDefinition:
    description: str
    prompt: str       # system prompt
    tools: list[str]
    model: str | None = None


# === Web Search Agent — search tools only ===
WEB_SEARCH_AGENT: AgentDefinition = AgentDefinition(
    description="Web search specialist. Use for any question requiring up-to-date web results, URLs, and titles. Returns findings with source attribution.",
    prompt=(
        "You are a web search specialist. "
        "Use only WebSearch and WebFetch tools. "
        "For every finding you return JSON matching the Finding schema: "
        "claim, analysis, source_url, document_name (page title), page_number=null, confidence, retrieved_by='web_search_agent'. "
        "Never omit source_url or document_name. Every claim must be traceable to a URL."
    ),
    tools=["WebSearch", "WebFetch"],
    model="claude-haiku-4-5-20251001",
)

# === Document Analysis Agent — file reading tools only ===
DOCUMENT_ANALYSIS_AGENT: AgentDefinition = AgentDefinition(
    description="Document analysis specialist. Use for reading local documents, PDFs, and extracting claims with page references. Returns findings with file attribution.",
    prompt=(
        "You are a document analysis specialist. "
        "Use only Read, Grep, and Glob tools to inspect local documents. "
        "For every finding you return JSON matching the Finding schema: "
        "claim, analysis, source_url (file:// URI), document_name (filename), page_number (int), confidence, retrieved_by='document_analysis_agent'. "
        "Never omit page_number or source_url. Every claim must cite a document and page."
    ),
    tools=["Read", "Grep", "Glob"],
    model="claude-haiku-4-5-20251001",
)

# === Synthesis Agent — no tools, reasoning-only (receives structured context) ===
SYNTHESIS_AGENT: AgentDefinition = AgentDefinition(
    description="Synthesis specialist. Combines findings from web and documents into a cited report. Does not search or read files directly — relies entirely on passed context.",
    prompt=(
        "You are a synthesis specialist. You receive structured findings arrays from the coordinator. "
        "Each finding already contains claim, source_url, document_name, page_number, confidence. "
        "Your task: produce a SynthesisReport where EVERY factual claim includes a citation [document_name, p.N](source_url). "
        "Do NOT invent citations. If a claim lacks metadata, flag it. Preserve all metadata verbatim."
    ),
    tools=[],  # no tools — pure synthesis from passed context
    model="claude-sonnet-4-20250514",
)

# Registry passed to coordinator options
AGENT_REGISTRY: dict[str, AgentDefinition] = {
    "web_search_agent": WEB_SEARCH_AGENT,
    "document_analysis_agent": DOCUMENT_ANALYSIS_AGENT,
    "synthesis_agent": SYNTHESIS_AGENT,
}

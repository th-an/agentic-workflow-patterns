"""
Structured Metadata Models — Fix for Attribution Failure

The exam tests the failure pattern: synthesis agent produces unsourced claims
because coordinator stripped metadata and passed only claim text.
Solution: separate content from source attribution via structured types.
"""
from dataclasses import dataclass, asdict
from typing import List, Literal
import json


@dataclass
class Finding:
    """
    Structured output format that separates content from metadata.
    Every finding from subagents MUST include both content fields and metadata fields.
    """
    # Content fields
    claim: str              # The factual claim / analysis text
    analysis: str           # Detailed analysis supporting the claim (optional for web search)

    # Metadata fields — required for attribution
    source_url: str         # Origin URL (web) or file:// URI (document)
    document_name: str      # Human-readable document / page title
    page_number: int | None # Page reference (None for web results)
    confidence: float       # 0.0-1.0 self-rated confidence
    retrieved_by: Literal["web_search_agent", "document_analysis_agent"]

    def to_dict(self) -> dict:
        return asdict(self)

    def citation(self) -> str:
        """Formatted citation for synthesis attribution."""
        if self.page_number is not None:
            return f"[{self.document_name}, p.{self.page_number}]({self.source_url})"
        return f"[{self.document_name}]({self.source_url})"


@dataclass
class SynthesisClaim:
    """A claim in the final report — must be attributed."""
    claim: str
    source_url: str
    document_name: str
    page_number: int | None
    confidence: float


@dataclass
class SynthesisReport:
    """Output of the synthesis subagent — every claim must have attribution."""
    summary: str
    claims: List[SynthesisClaim]
    methodology: str

    def verify_attribution(self) -> tuple[bool, List[str]]:
        """
        Verification step (exam step 5): every claim must have source_url + document_name.
        Returns (passed, errors).
        """
        errors = []
        for i, c in enumerate(self.claims):
            if not c.source_url or not c.source_url.strip():
                errors.append(f"Claim {i} '{c.claim[:40]}...' missing source_url (orphaned claim)")
            if not c.document_name or not c.document_name.strip():
                errors.append(f"Claim {i} '{c.claim[:40]}...' missing document_name")
            # page_number required for document findings
            if c.page_number is None and c.source_url.startswith("file://"):
                errors.append(f"Claim {i} '{c.claim[:40]}...' missing page_number for document source")
        return (len(errors) == 0, errors)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


# JSON Schema for LLM structured output (e.g., tool output or prompt constraint)
FINDING_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "claim": {"type": "string", "description": "Factual claim text"},
        "analysis": {"type": "string", "description": "Supporting analysis"},
        "source_url": {"type": "string", "description": "Source URL or file URI"},
        "document_name": {"type": "string", "description": "Title of source document / webpage"},
        "page_number": {"type": ["integer", "null"], "description": "Page number (null for web)"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "retrieved_by": {"type": "string", "enum": ["web_search_agent", "document_analysis_agent"]}
    },
    "required": ["claim", "source_url", "document_name", "confidence", "retrieved_by"]
}

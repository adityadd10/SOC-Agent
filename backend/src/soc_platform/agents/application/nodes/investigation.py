"""Investigation node — **v2 stub**: would perform deeper multi-hop
evidence gathering for ambiguous cases before risk scoring
(docs/architecture/01-system-architecture.md's Layer 6 section). v1 is a
pure pass-through contributing no additional evidence.
"""

from __future__ import annotations

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import InvestigationResult
from soc_platform.shared_kernel.domain.value_objects import Confidence, Evidence

NODE_NAME = "investigation"


async def run(state: AgentState) -> dict:
    result = InvestigationResult(additional_evidence=(), confidence=Confidence(0.5))

    evidence = Evidence(
        description="Investigation node is a v2 stub — no additional multi-hop "
        "evidence gathered.",
        source=None,
        confidence=Confidence(0.5),
    )

    return {
        "investigation": result,
        "evidence_log": (evidence,),
        "completed_nodes": (NODE_NAME,),
    }

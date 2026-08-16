"""Explanation node — **v2 stub**: would generate a dedicated analyst-facing
narrative, kept separate from the Report node's structured output
(docs/architecture/01-system-architecture.md's Layer 6 section). v1 returns
a fixed, templated one-line narrative built from whatever the Decision node
already produced — genuinely no LLM call.
"""

from __future__ import annotations

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import ExplanationResult
from soc_platform.shared_kernel.domain.value_objects import Confidence, Evidence

NODE_NAME = "explanation"


async def run(state: AgentState) -> dict:
    decision = state.get("decision")
    narrative = (
        f"Recommended action: {decision.recommended_action}."
        if decision
        else "No decision available yet."
    )

    result = ExplanationResult(narrative=narrative, confidence=Confidence(0.5))

    evidence = Evidence(
        description="Explanation node is a v2 stub — templated narrative, no "
        "dedicated LLM narrative pass yet.",
        source=None,
        confidence=Confidence(0.5),
    )

    return {
        "explanation": result,
        "evidence_log": (evidence,),
        "completed_nodes": (NODE_NAME,),
    }

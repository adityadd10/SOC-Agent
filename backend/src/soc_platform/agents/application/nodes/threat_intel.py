"""Threat Intelligence node — **v2 stub** (docs/architecture/
01-system-architecture.md's Layer 6 section: "interface defined now
(input: entities; output: TI verdicts + confidence), implementation
deferred"). v1 always returns an empty verdict set at fixed confidence —
Context Engine (Layer 4) already supplies the baseline TI lookup
(`ucso.threat_intel`) this node would deepen with LLM-driven correlation
in v2.
"""

from __future__ import annotations

from soc_platform.agents.domain.agent_state import AgentState
from soc_platform.agents.domain.node_results import ThreatIntelResult
from soc_platform.shared_kernel.domain.value_objects import Confidence, Evidence

NODE_NAME = "threat_intel"


async def run(state: AgentState) -> dict:
    result = ThreatIntelResult(verdicts=(), confidence=Confidence(0.5))

    evidence = Evidence(
        description=(
            "Threat Intelligence node is a v2 stub — no deeper TI correlation "
            "performed beyond Layer 4's baseline lookup."
        ),
        source=None,
        confidence=Confidence(0.5),
    )

    return {
        "threat_intel": result,
        "evidence_log": (evidence,),
        "completed_nodes": (NODE_NAME,),
    }

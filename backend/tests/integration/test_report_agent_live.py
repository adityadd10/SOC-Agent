"""Requires a real `GOOGLE_API_KEY` (Module M30) — belongs in
tests/integration/, not beside `agents`' fake-backed unit tests, per
docs/architecture/02-folder-structure.md §5.

Deliberately **one test, one real Gemma call** — same free-tier quota
discipline as this module's other live tests. Proves Report's real
narrative-writing call works end to end against a real model response.
"""

from __future__ import annotations

import pytest
from tests.agents.fixtures import make_ucso

from soc_platform.agents.application.nodes import report
from soc_platform.agents.domain.agent_state import initial_state
from soc_platform.agents.domain.node_results import DecisionResult, RiskAssessmentResult
from soc_platform.agents.infrastructure.gemma_client import GemmaClient, MissingApiKeyError
from soc_platform.platform_core.config import get_settings
from soc_platform.shared_kernel.domain.value_objects import Confidence, RiskScore


@pytest.mark.asyncio
async def test_report_writes_a_real_grounded_narrative_via_live_gemma() -> None:
    settings = get_settings()
    try:
        llm = GemmaClient(api_key=settings.google_api_key, model=settings.gemma_model)
    except MissingApiKeyError:
        pytest.skip("GOOGLE_API_KEY not set — see infra/README.md")

    state = initial_state(make_ucso(known_malicious=True))
    state["risk_assessment"] = RiskAssessmentResult(
        rule_component_score=RiskScore(80.0), llm_component_score=None, final_score=RiskScore(80.0)
    )
    state["decision"] = DecisionResult(
        recommended_action="escalate",
        confidence=Confidence(0.8),
        reasoning="known-malicious indicator involved",
    )

    result = await report.run(state, llm=llm)

    r = result["report"]
    assert r.narrative is not None
    assert len(r.narrative) > 0
    # Grounding guarantee: Report never overrides what Decision already chose.
    assert r.recommended_action == "escalate"

"""Requires a real `GOOGLE_API_KEY` (Module M28) — belongs in
tests/integration/, not beside `agents`' fake-backed unit tests, per
docs/architecture/02-folder-structure.md §5.

Deliberately **one test, one real Gemma call** — same free-tier quota
discipline as M25's/M27's live tests. This test's job is to prove the real
weighted combination happens against a real model response, not to
exhaustively test scoring quality (that's what `tests/agents/
test_nodes.py`'s fake-backed cases already do, for free, on every run).
"""

from __future__ import annotations

import pytest
from tests.agents.fixtures import make_ucso

from soc_platform.agents.application.nodes import risk_assessment
from soc_platform.agents.domain.agent_state import initial_state
from soc_platform.agents.infrastructure.gemma_client import GemmaClient, MissingApiKeyError
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_risk_score_is_a_real_weighted_combination_via_live_gemma() -> None:
    settings = get_settings()
    try:
        llm = GemmaClient(api_key=settings.google_api_key, model=settings.gemma_model)
    except MissingApiKeyError:
        pytest.skip("GOOGLE_API_KEY not set — see infra/README.md")

    state = initial_state(make_ucso(known_malicious=True, is_anomalous_location=True))

    result = await risk_assessment.run(state, llm=llm)

    assessment = result["risk_assessment"]
    assert assessment.llm_component_score is not None
    assert 0.0 <= assessment.llm_component_score.value <= 100.0
    # The real weighting formula, not a passthrough of either component alone.
    expected = round(
        0.6 * assessment.rule_component_score.value + 0.4 * assessment.llm_component_score.value,
        1,
    )
    assert assessment.final_score.value == expected
    assert any(f.factor == "llm_reasoning" for f in assessment.contributing_factors)

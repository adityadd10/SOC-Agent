"""Requires the live M8 infra stack (Qdrant, real BGE model) and a real
`GOOGLE_API_KEY` — belongs in tests/integration/, not beside `agents`'
fake-backed unit tests, per docs/architecture/02-folder-structure.md §5.

Deliberately **one test, one real Gemma call** — same free-tier quota
discipline as this module's other live tests. Proves the real wire-up
(real Qdrant retrieval over the real playbooks from M21, grounding a real
Gemma decision call, with the risk-band floor enforced against a real
response) works end to end.
"""

from __future__ import annotations

import pytest
from tests.agents.fixtures import _event, make_ucso

from soc_platform.agents.application.nodes import decision
from soc_platform.agents.domain.agent_state import initial_state
from soc_platform.agents.domain.node_results import RiskAssessmentResult
from soc_platform.agents.infrastructure.gemma_client import GemmaClient, MissingApiKeyError
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.infrastructure.bge_embedding_service import BgeEmbeddingService
from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.knowledge.infrastructure.qdrant_adapter import QdrantVectorStore
from soc_platform.platform_core.config import get_settings
from soc_platform.shared_kernel.domain.value_objects import RiskScore


@pytest.mark.asyncio
async def test_decision_grounds_a_real_gemma_choice_in_real_playbook_retrieval() -> None:
    settings = get_settings()
    try:
        llm = GemmaClient(api_key=settings.google_api_key, model=settings.gemma_model)
    except MissingApiKeyError:
        pytest.skip("GOOGLE_API_KEY not set — see infra/README.md")

    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    memory = MemoryManagerService(BgeEmbeddingService(), vector_store, graph_store)

    try:
        event = _event(
            class_name="Authentication",
            activity_name="logon_failed",
            message="5 consecutive failed login attempts for user j.alvarez within 60 seconds.",
        )
        state = initial_state(make_ucso(event=event))
        # A high-risk assessment, as a real M28 run would produce for this
        # exact signature — sets the floor to {escalate, auto_remediate_candidate}.
        state["risk_assessment"] = RiskAssessmentResult(
            rule_component_score=RiskScore(80.0),
            llm_component_score=None,
            final_score=RiskScore(80.0),
        )

        result = await decision.run(state, llm=llm, memory=memory)
    finally:
        await vector_store.close()
        await graph_store.close()

    dec = result["decision"]
    # The grounding guarantee: whatever Gemma returned, it was constrained
    # to the high-risk-band allowed set (never "suppress").
    assert dec.recommended_action in ("escalate", "auto_remediate_candidate")
    if dec.recommended_action == "auto_remediate_candidate":
        assert dec.retrieved_playbook_ids  # the citation requirement actually held

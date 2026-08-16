"""Requires the live M8 infra stack (Qdrant, real BGE model) and a real
`GOOGLE_API_KEY` — belongs in tests/integration/, not beside `agents`'
fake-backed unit tests, per docs/architecture/02-folder-structure.md §5.

Deliberately **one test, one real Gemma call** — same free-tier quota
discipline as M25's `test_parser_agent_gemma_live.py`. This test's job is
to prove the real wire-up (real Qdrant semantic retrieval over the real
MITRE technique docs from M19/M21, grounding a real Gemma selection call)
works end to end, not to exhaustively test prompt quality — that's what
`tests/agents/test_nodes.py`'s fake-backed cases already do, for free, on
every run.

Skips itself cleanly (not an error) when no key is configured.
"""

from __future__ import annotations

import pytest
from tests.agents.fixtures import _event, make_ucso

from soc_platform.agents.application.nodes import mitre_mapping
from soc_platform.agents.domain.agent_state import initial_state
from soc_platform.agents.infrastructure.gemma_client import GemmaClient, MissingApiKeyError
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.infrastructure.bge_embedding_service import BgeEmbeddingService
from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.knowledge.infrastructure.qdrant_adapter import QdrantVectorStore
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_mitre_mapping_grounds_a_real_gemma_selection_in_real_retrieval() -> None:
    settings = get_settings()
    try:
        llm = GemmaClient(api_key=settings.google_api_key, model=settings.gemma_model)
    except MissingApiKeyError:
        pytest.skip("GOOGLE_API_KEY not set — see infra/README.md")

    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    memory = MemoryManagerService(BgeEmbeddingService(), vector_store, graph_store)

    try:
        # A clear brute-force-authentication narrative — M19's real
        # candidates_for() maps this exact signature to T1110/T1110.001, and
        # M19/M21 ingested a real T1110 MITRE technique doc, so both the
        # preliminary-candidate path and the retrieval path have real
        # grounding to offer the LLM.
        event = _event(
            class_name="Authentication",
            activity_name="logon_failed",
            message="5 consecutive failed login attempts for user j.alvarez within 60 seconds.",
        )
        state = initial_state(make_ucso(event=event, preliminary_mitre_candidates=("T1110",)))

        result = await mitre_mapping.run(state, llm=llm, memory=memory)
    finally:
        await vector_store.close()
        await graph_store.close()

    mitre = result["mitre_mapping"]
    assert mitre.retrieved_candidate_ids  # real Qdrant retrieval found real MITRE docs
    assert mitre.confidence.value == 0.75  # the real LLM-selection path, not a fallback
    # Grounding guarantee: nothing the LLM returned could be outside the pool.
    candidate_pool = {"T1110"} | set(mitre.retrieved_candidate_ids)
    assert set(mitre.technique_ids) <= candidate_pool

"""Requires the live M8 infra stack (Neo4j) — belongs in tests/integration/,
not beside `agents`' fake-backed unit tests, per
docs/architecture/02-folder-structure.md §5.

Unlike M25's Parser live test, there's no external-quota reason to keep
this to one call — Qdrant/Neo4j are self-hosted, so this file proves both
of Correlation's real states: querying a real, currently-Incident-less
graph (honestly empty) and querying a graph seeded with a minimal synthetic
`Incident` fixture (the same pattern `test_neo4j_read_queries_live.py`
established in M23) to prove `correlation.run()`'s real wiring surfaces a
genuine campaign match end to end, not just that `MemoryManagerService`
itself can (M23 already proved that in isolation).
"""

from __future__ import annotations

import hashlib
import uuid

import pytest
from tests.agents.fixtures import _event, make_ucso

from soc_platform.agents.application.nodes import correlation
from soc_platform.agents.domain.agent_state import initial_state
from soc_platform.events.domain.normalized_event import Observable
from soc_platform.knowledge.application.memory_manager import MemoryManagerService
from soc_platform.knowledge.infrastructure.bge_embedding_service import BgeEmbeddingService
from soc_platform.knowledge.infrastructure.neo4j_adapter import Neo4jGraphStore
from soc_platform.knowledge.infrastructure.qdrant_adapter import QdrantVectorStore
from soc_platform.platform_core.config import get_settings


@pytest.mark.asyncio
async def test_blast_radius_against_a_real_seeded_asset_is_honestly_empty() -> None:
    """The honest, current-state answer for a real M18 seed asset: no
    Incident exists yet in the real graph, so Correlation's real query
    correctly finds nothing — matching M23's own live assertion, now proven
    from inside a real node run instead of a direct `MemoryManagerService`
    call.
    """
    settings = get_settings()
    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    memory = MemoryManagerService(BgeEmbeddingService(), vector_store, graph_store)

    try:
        # fixtures.make_ucso()'s default asset is the real M18 seed asset.
        state = initial_state(make_ucso())
        result = await correlation.run(state, memory=memory)
    finally:
        await vector_store.close()
        await graph_store.close()

    assert result["correlation"].blast_radius == ()


@pytest.mark.asyncio
async def test_campaign_match_is_surfaced_end_to_end_through_a_real_node_run() -> None:
    settings = get_settings()
    marker = str(uuid.uuid4())
    # 250*250 = 62500 possible values via hashlib (not the builtin, per-process
    # -randomized `hash()`) — same collision-avoidance fix M23's own
    # campaign-detection test needed after this session's many repeated runs
    # against the same live dev Neo4j instance (see that test's docstring).
    digest = hashlib.sha256(marker.encode()).digest()
    ip = f"203.0.{digest[0] % 250 + 1}.{digest[1] % 250 + 1}"
    incident_id = f"test-incident-{marker}"

    vector_store = QdrantVectorStore(settings.qdrant_url)
    graph_store = Neo4jGraphStore(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    memory = MemoryManagerService(BgeEmbeddingService(), vector_store, graph_store)

    try:
        async with graph_store._driver.session() as session:  # noqa: SLF001 — test fixture setup
            await session.run(
                """
                MERGE (o:Observable {value: $ip, type: 'ip'})
                MERGE (i:Incident {incident_id: $incidentId})
                SET i.risk_score = 90.0, i.created_at = datetime()
                MERGE (i)-[:INVOLVES_OBSERVABLE]->(o)
                """,
                ip=ip,
                incidentId=incident_id,
            )

        event = _event(observables=(Observable(type="ip", value=ip),))
        state = initial_state(make_ucso(event=event))
        result = await correlation.run(state, memory=memory)
    finally:
        await vector_store.close()
        await graph_store.close()

    matches = result["correlation"].campaign_matches
    assert any(m.incident_id == incident_id for m in matches)
    assert result["evidence_log"][0].confidence.value == 0.6
